"""File PostgreSQL durable pour les missions Harmonia.

La file est désactivée par défaut. L'API peut y déposer les missions lorsque
MISSION_QUEUE_ENABLED=true ; un processus séparé (python -m app.mission_worker)
les consomme. Les baux avec jeton de génération empêchent un ancien worker
de valider un job repris par un autre processus.
"""
from uuid import UUID

from psycopg import Connection


def enqueue_mission(
    conn: Connection,
    *,
    mission_id: UUID,
    organization_id: UUID,
    created_by: UUID,
    priority: int = 0,
    model_id: str | None = None,
    reasoning_effort: str | None = None,
) -> dict:
    row = conn.execute(
        """
        insert into public.mission_jobs
            (mission_id, organization_id, created_by, priority, status, available_at, model_id, reasoning_effort)
        values (%s, %s, %s, %s, 'queued', clock_timestamp(), %s, %s)
        on conflict (mission_id) do update
        set status = 'queued',
            attempt_count = 0,
            priority = greatest(public.mission_jobs.priority, excluded.priority),
            model_id = excluded.model_id,
            reasoning_effort = excluded.reasoning_effort,
            available_at = clock_timestamp(),
            locked_by = null,
            locked_at = null,
            lease_expires_at = null,
            last_heartbeat_at = null,
            last_error = null,
            updated_at = clock_timestamp(),
            finished_at = null
        where public.mission_jobs.status in ('completed', 'failed', 'cancelled')
        returning id, status, attempt_count
        """,
        (mission_id, organization_id, created_by, priority, model_id, reasoning_effort),
    ).fetchone()
    if row is None:
        row = conn.execute(
            """
            select id, status, attempt_count
            from public.mission_jobs
            where mission_id = %s
            """,
            (mission_id,),
        ).fetchone()
    conn.commit()
    return row


def claim_next_job(conn: Connection, worker_id: str, lease_seconds: int = 300) -> dict | None:
    """Réclame atomiquement un job disponible ou dont le bail a expiré."""
    exhausted = conn.execute(
        """
        update public.mission_jobs
        set status = 'failed', locked_by = null, locked_at = null,
            lease_expires_at = null, last_heartbeat_at = null,
            last_error = coalesce(last_error, 'Lease expiré après le nombre maximal de tentatives.'),
            finished_at = clock_timestamp(), updated_at = clock_timestamp()
        where status = 'running' and lease_expires_at < clock_timestamp()
          and attempt_count >= max_attempts
        returning mission_id
        """
    ).fetchall()
    if exhausted:
        mission_ids = [row["mission_id"] for row in exhausted]
        failure = {
            "error": "mission_worker_exhausted",
            "category": "worker_exhausted",
            "retryable": False,
            "message": "Le traitement a échoué après plusieurs tentatives du worker. Les tâches non terminées ont été clôturées.",
        }
        conn.execute(
            """
            update public.tasks
            set status = 'failed',
                output = coalesce(output, '{}'::jsonb) || %s::jsonb
            where mission_id = any(%s) and status in ('queued', 'running')
            """,
            (__import__("json").dumps(failure), mission_ids),
        )
        conn.execute(
            "update public.missions set status = 'failed' where id = any(%s) and status = 'running'",
            (mission_ids,),
        )
        conn.commit()
    return conn.execute(
        """
        with candidate as (
            select id
            from public.mission_jobs
            where (
                (status = 'queued' and available_at <= clock_timestamp())
                or
                (status = 'running' and lease_expires_at < clock_timestamp())
            )
              and attempt_count < max_attempts
            order by priority desc, available_at asc, created_at asc
            for update skip locked
            limit 1
        )
        update public.mission_jobs as job
        set status = 'running',
            attempt_count = job.attempt_count + 1,
            locked_by = %s,
            locked_at = clock_timestamp(),
            lease_expires_at = clock_timestamp() + (%s * interval '1 second'),
            last_heartbeat_at = clock_timestamp(),
            lease_generation = job.lease_generation + 1,
            started_at = coalesce(job.started_at, clock_timestamp()),
            updated_at = clock_timestamp()
        from candidate
        where job.id = candidate.id
        returning job.id, job.mission_id, job.organization_id, job.created_by,
                  job.attempt_count, job.max_attempts, job.lease_generation,
                  job.model_id, job.reasoning_effort
        """,
        (worker_id, lease_seconds),
    ).fetchone()


def heartbeat(conn: Connection, job_id: UUID, worker_id: str, generation: int, lease_seconds: int) -> bool:
    row = conn.execute(
        """
        update public.mission_jobs
        set last_heartbeat_at = clock_timestamp(),
            lease_expires_at = clock_timestamp() + (%s * interval '1 second'),
            updated_at = clock_timestamp()
        where id = %s and status = 'running'
          and locked_by = %s and lease_generation = %s
        returning id
        """,
        (lease_seconds, job_id, worker_id, generation),
    ).fetchone()
    conn.commit()
    return row is not None


def complete_job(conn: Connection, job_id: UUID, worker_id: str, generation: int) -> bool:
    row = conn.execute(
        """
        update public.mission_jobs
        set status = 'completed', locked_by = null, locked_at = null,
            lease_expires_at = null, last_heartbeat_at = null,
            last_error = null, finished_at = clock_timestamp(),
            updated_at = clock_timestamp()
        where id = %s and status = 'running'
          and locked_by = %s and lease_generation = %s
        returning id
        """,
        (job_id, worker_id, generation),
    ).fetchone()
    conn.commit()
    return row is not None


def fail_job(
    conn: Connection,
    job: dict,
    worker_id: str,
    error: str,
    *,
    retry_delay_seconds: int,
) -> bool:
    row = conn.execute(
        """
        update public.mission_jobs
        set status = case when attempt_count >= max_attempts then 'failed' else 'queued' end,
            available_at = clock_timestamp() + (%s * interval '1 second'),
            locked_by = null, locked_at = null, lease_expires_at = null,
            last_heartbeat_at = null, last_error = left(%s, 2000),
            finished_at = case when attempt_count >= max_attempts then clock_timestamp() else null end,
            updated_at = clock_timestamp()
        where id = %s and status = 'running'
          and locked_by = %s and lease_generation = %s
        returning status
        """,
        (retry_delay_seconds, error, job["id"], worker_id, job["lease_generation"]),
    ).fetchone()
    if row and row["status"] == "failed":
        failure = {
            "error": "mission_worker_exhausted",
            "category": "worker_exhausted",
            "retryable": False,
            "message": "Le traitement a échoué après plusieurs tentatives du worker. Les tâches non terminées ont été clôturées.",
        }
        conn.execute(
            """
            update public.tasks
            set status = 'failed',
                output = coalesce(output, '{}'::jsonb) || %s::jsonb
            where mission_id = %s and status in ('queued', 'running')
            """,
            (__import__("json").dumps(failure), job["mission_id"]),
        )
        conn.execute(
            "update public.missions set status = 'failed' where id = %s and status = 'running'",
            (job["mission_id"],),
        )
    conn.commit()
    return row is not None
