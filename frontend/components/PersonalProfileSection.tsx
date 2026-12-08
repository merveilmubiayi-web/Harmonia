"use client";

import { FormEvent, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { CVProfileSuggestion, UserProfile } from "@/lib/types";
import { CVImportSection } from "./CVImportSection";

export function PersonalProfileSection() {
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [displayName, setDisplayName] = useState("");
  const [phone, setPhone] = useState("");
  const [location, setLocation] = useState("");
  const [timezone, setTimezone] = useState("Africa/Kinshasa");
  const [language, setLanguage] = useState("fr");
  const [headline, setHeadline] = useState("");
  const [currentRole, setCurrentRole] = useState("");
  const [company, setCompany] = useState("");
  const [industry, setIndustry] = useState("");
  const [summary, setSummary] = useState("");
  const [skills, setSkills] = useState("");
  const [experience, setExperience] = useState("");
  const [education, setEducation] = useState("");
  const [targetRoles, setTargetRoles] = useState("");
  const [preferredLocation, setPreferredLocation] = useState("");
  const [contractTypes, setContractTypes] = useState("");
  const [salaryRange, setSalaryRange] = useState("");
  const [remotePreference, setRemotePreference] = useState("any");
  const [availability, setAvailability] = useState("open");
  const [hoursPerWeek, setHoursPerWeek] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);

  useEffect(() => {
    let active = true;
    api.myProfile().then((data) => {
      if (!active) return;
      setProfile(data);
      setDisplayName(data.personal.display_name || "");
      setPhone(data.personal.phone || "");
      setLocation(data.personal.location || "");
      setTimezone(data.personal.timezone || "Africa/Kinshasa");
      setLanguage(data.personal.preferred_language || "fr");
      setHeadline(data.professional?.headline || "");
      setCurrentRole(data.professional?.current_role || "");
      setCompany(data.professional?.company_name || "");
      setIndustry(data.professional?.industry || "");
      setSummary(data.professional?.summary || "");
      setSkills((data.professional?.skills || []).join(", "));
      setExperience((data.professional?.experience || []).map((item) =>
        [item.role, item.company, item.start_date, item.end_date, item.description].map((value) => String(value || "")).join(" | ")
      ).join("\n"));
      setEducation((data.professional?.education || []).map((item) =>
        [item.degree, item.institution, item.year, item.field].map((value) => String(value || "")).join(" | ")
      ).join("\n"));
      const preferences = data.professional?.job_preferences || {};
      setTargetRoles(Array.isArray(preferences.target_roles) ? preferences.target_roles.join(", ") : "");
      setPreferredLocation(String(preferences.location || ""));
      setContractTypes(Array.isArray(preferences.contract_types) ? preferences.contract_types.join(", ") : "");
      setSalaryRange(String(preferences.salary_range || ""));
      setRemotePreference(String(preferences.remote || "any"));
      const schedule = data.professional?.availability || {};
      setAvailability(String(schedule.status || "open"));
      setHoursPerWeek(schedule.hours_per_week == null ? "" : String(schedule.hours_per_week));
    }).catch((err) => {
      if (active) setError(err instanceof ApiError ? err.message : "Impossible de charger votre profil.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving) return;
    setSaving(true);
    setError(null);
    setSuccess(false);
    try {
      const experienceItems = experience.split("\n").map((line) => line.trim()).filter(Boolean).map((line) => {
        const [role, company, start_date, end_date, description] = line.split("|").map((part) => part.trim());
        if (!role) throw new Error("Chaque expérience doit commencer par un intitulé de poste.");
        return { role, company, start_date, end_date, description };
      });
      const educationItems = education.split("\n").map((line) => line.trim()).filter(Boolean).map((line) => {
        const [degree, institution, year, field] = line.split("|").map((part) => part.trim());
        if (!degree) throw new Error("Chaque formation doit commencer par un diplôme ou une formation.");
        return { degree, institution, year, field };
      });
      const hours = hoursPerWeek.trim() ? Number(hoursPerWeek) : null;
      if (hours !== null && (!Number.isFinite(hours) || hours < 1 || hours > 80)) {
        throw new Error("Le nombre d'heures disponibles doit être compris entre 1 et 80.");
      }
      const data = await api.updateMyProfile({
        personal: {
          display_name: displayName.trim() || null,
          phone: phone.trim() || null,
          location: location.trim() || null,
          timezone: timezone.trim() || "Africa/Kinshasa",
          preferred_language: language,
        },
        professional: {
          headline: headline.trim() || null,
          current_role: currentRole.trim() || null,
          company_name: company.trim() || null,
          industry: industry.trim() || null,
          summary: summary.trim() || null,
          skills: skills.split(",").map((item) => item.trim()).filter(Boolean).slice(0, 80),
          experience: experienceItems,
          education: educationItems,
          job_preferences: {
            target_roles: targetRoles.split(",").map((item) => item.trim()).filter(Boolean),
            location: preferredLocation.trim() || null,
            contract_types: contractTypes.split(",").map((item) => item.trim()).filter(Boolean),
            salary_range: salaryRange.trim() || null,
            remote: remotePreference,
          },
          availability: { status: availability, hours_per_week: hours },
        },
      });
      setProfile(data);
      setSuccess(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : err instanceof ApiError ? err.message : "Enregistrement impossible.");
    } finally {
      setSaving(false);
    }
  }

  const fieldStyle = {
    width: "100%", background: "var(--bg-sunken)", border: "1px solid var(--border)",
    borderRadius: 7, padding: "10px 12px", color: "var(--text)", minWidth: 0,
  } as const;
  const labelStyle = { display: "block", color: "var(--text-muted)", fontSize: 12, marginBottom: 5 } as const;

  return (
    <section>
      <h2 style={{ fontSize: 18, marginBottom: 6 }}>Profil personnel et professionnel</h2>
      <p style={{ color: "var(--text-faint)", fontSize: 12.5, marginBottom: 14 }}>
        Ces informations aident ATLAS à comprendre votre parcours, vos compétences et votre contexte.
        Votre profil personnel reste privé et séparé des organisations.
      </p>
      {error && <div className="error-banner" style={{ marginBottom: 12 }}>{error}</div>}
      {success && <div role="status" style={{ marginBottom: 12, color: "var(--success)", fontSize: 13 }}>Profil enregistré.</div>}
      <CVImportSection onApply={(suggestion: CVProfileSuggestion) => {
        if (suggestion.headline) setHeadline(suggestion.headline);
        if (suggestion.current_role) setCurrentRole(suggestion.current_role);
        if (suggestion.company_name) setCompany(suggestion.company_name);
        if (suggestion.industry) setIndustry(suggestion.industry);
        if (suggestion.summary) setSummary(suggestion.summary);
        if (suggestion.skills) setSkills(suggestion.skills.join(", "));
        if (suggestion.experience) setExperience(suggestion.experience.map((item) =>
          [item.role, item.company, item.start_date, item.end_date, item.description].map((value) => String(value ?? "")).join(" | ")
        ).join("\n"));
        if (suggestion.education) setEducation(suggestion.education.map((item) =>
          [item.degree, item.institution, item.year, item.field].map((value) => String(value ?? "")).join(" | ")
        ).join("\n"));
      }} />
      {loading ? <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Chargement du profil…</p> : (
        <form onSubmit={save} className="card" style={{ display: "grid", gap: 14 }}>
          <div>
            <h3 style={{ fontSize: 14, marginBottom: 10 }}>Informations personnelles</h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(190px,1fr))", gap: 10 }}>
              <label><span style={labelStyle}>Nom affiché</span><input style={fieldStyle} maxLength={120} value={displayName} onChange={(e) => setDisplayName(e.target.value)} /></label>
              <label><span style={labelStyle}>Téléphone</span><input style={fieldStyle} maxLength={40} value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
              <label><span style={labelStyle}>Ville / pays</span><input style={fieldStyle} maxLength={160} value={location} onChange={(e) => setLocation(e.target.value)} placeholder="Kinshasa, RDC" /></label>
              <label><span style={labelStyle}>Fuseau horaire</span><input style={fieldStyle} maxLength={80} value={timezone} onChange={(e) => setTimezone(e.target.value)} /></label>
              <label><span style={labelStyle}>Langue préférée</span><select style={fieldStyle} value={language} onChange={(e) => setLanguage(e.target.value)}><option value="fr">Français</option><option value="en">English</option></select></label>
            </div>
          </div>
          <div style={{ borderTop: "1px solid var(--border)", paddingTop: 14 }}>
            <h3 style={{ fontSize: 14, marginBottom: 10 }}>Contexte professionnel</h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(190px,1fr))", gap: 10 }}>
              <label><span style={labelStyle}>Titre professionnel</span><input style={fieldStyle} maxLength={180} value={headline} onChange={(e) => setHeadline(e.target.value)} placeholder="Développeur Full-Stack" /></label>
              <label><span style={labelStyle}>Poste actuel</span><input style={fieldStyle} maxLength={160} value={currentRole} onChange={(e) => setCurrentRole(e.target.value)} /></label>
              <label><span style={labelStyle}>Entreprise</span><input style={fieldStyle} maxLength={160} value={company} onChange={(e) => setCompany(e.target.value)} /></label>
              <label><span style={labelStyle}>Secteur</span><input style={fieldStyle} maxLength={120} value={industry} onChange={(e) => setIndustry(e.target.value)} /></label>
            </div>
            <label style={{ display: "block", marginTop: 10 }}><span style={labelStyle}>Présentation professionnelle</span><textarea style={{ ...fieldStyle, minHeight: 100, resize: "vertical" }} maxLength={5000} value={summary} onChange={(e) => setSummary(e.target.value)} placeholder="Expérience, responsabilités, objectifs et domaines d'expertise…" /></label>
            <label style={{ display: "block", marginTop: 10 }}><span style={labelStyle}>Compétences (séparées par des virgules)</span><input style={fieldStyle} value={skills} onChange={(e) => setSkills(e.target.value)} placeholder="React, Python, gestion de projet…" /></label>
          </div>
          <div style={{ borderTop: "1px solid var(--border)", paddingTop: 14 }}>
            <h3 style={{ fontSize: 14, marginBottom: 6 }}>Parcours et formations</h3>
            <p style={{ color: "var(--text-faint)", fontSize: 11.5, marginBottom: 10 }}>Une ligne par entrée. Séparez les informations par le caractère |.</p>
            <label style={{ display: "block", marginBottom: 10 }}><span style={labelStyle}>Expériences : Poste | Entreprise | Début | Fin | Description</span><textarea style={{ ...fieldStyle, minHeight: 90, resize: "vertical" }} value={experience} onChange={(e) => setExperience(e.target.value)} placeholder={"Développeur Full-Stack | Société | 2024 | Aujourd’hui | Création d’applications web"} /></label>
            <label style={{ display: "block" }}><span style={labelStyle}>Formations : Diplôme | Établissement | Année | Domaine</span><textarea style={{ ...fieldStyle, minHeight: 75, resize: "vertical" }} value={education} onChange={(e) => setEducation(e.target.value)} placeholder={"Licence en Informatique de Gestion | Université | 2027 | Informatique"} /></label>
          </div>
          <div style={{ borderTop: "1px solid var(--border)", paddingTop: 14 }}>
            <h3 style={{ fontSize: 14, marginBottom: 10 }}>Préférences professionnelles</h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(190px,1fr))", gap: 10 }}>
              <label><span style={labelStyle}>Postes recherchés</span><input style={fieldStyle} value={targetRoles} onChange={(e) => setTargetRoles(e.target.value)} placeholder="Développeur, Analyste…" /></label>
              <label><span style={labelStyle}>Lieu souhaité</span><input style={fieldStyle} value={preferredLocation} onChange={(e) => setPreferredLocation(e.target.value)} placeholder="Kinshasa, Remote…" /></label>
              <label><span style={labelStyle}>Types de contrat</span><input style={fieldStyle} value={contractTypes} onChange={(e) => setContractTypes(e.target.value)} placeholder="CDI, freelance, stage…" /></label>
              <label><span style={labelStyle}>Fourchette salariale souhaitée</span><input style={fieldStyle} value={salaryRange} onChange={(e) => setSalaryRange(e.target.value)} placeholder="Ex. 800–1200 USD/mois" /></label>
              <label><span style={labelStyle}>Télétravail</span><select style={fieldStyle} value={remotePreference} onChange={(e) => setRemotePreference(e.target.value)}><option value="any">Indifférent</option><option value="remote">À distance</option><option value="hybrid">Hybride</option><option value="onsite">Sur site</option></select></label>
            </div>
          </div>
          <div style={{ borderTop: "1px solid var(--border)", paddingTop: 14 }}>
            <h3 style={{ fontSize: 14, marginBottom: 10 }}>Disponibilités</h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(190px,1fr))", gap: 10 }}>
              <label><span style={labelStyle}>Situation</span><select style={fieldStyle} value={availability} onChange={(e) => setAvailability(e.target.value)}><option value="open">Disponible</option><option value="employed">En poste, à l’écoute</option><option value="unavailable">Pas disponible actuellement</option></select></label>
              <label><span style={labelStyle}>Heures disponibles par semaine</span><input style={fieldStyle} type="number" min="1" max="80" value={hoursPerWeek} onChange={(e) => setHoursPerWeek(e.target.value)} placeholder="Ex. 20" /></label>
            </div>
          </div>
          <div style={{ display: "flex", justifyContent: "flex-end", alignItems: "center", gap: 12 }}>
            <span style={{ color: "var(--text-faint)", fontSize: 11 }}>{profile?.professional ? "Profil professionnel existant" : "Nouveau profil professionnel"}</span>
            <button className="btn btn-primary" type="submit" disabled={saving}>{saving ? "Enregistrement…" : "Enregistrer le profil"}</button>
          </div>
        </form>
      )}
    </section>
  );
}
