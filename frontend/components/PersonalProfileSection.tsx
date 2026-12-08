"use client";

import { FormEvent, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { UserProfile } from "@/lib/types";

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
        },
      });
      setProfile(data);
      setSuccess(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Enregistrement impossible.");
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
          <div style={{ display: "flex", justifyContent: "flex-end", alignItems: "center", gap: 12 }}>
            <span style={{ color: "var(--text-faint)", fontSize: 11 }}>{profile?.professional ? "Profil professionnel existant" : "Nouveau profil professionnel"}</span>
            <button className="btn btn-primary" type="submit" disabled={saving}>{saving ? "Enregistrement…" : "Enregistrer le profil"}</button>
          </div>
        </form>
      )}
    </section>
  );
}
