"use client";

import { FormEvent, useState } from "react";
import { useAuth } from "@/app/providers";
import { supabase } from "@/lib/supabase";

function FieldIcon({name}:{name:"user"|"mail"|"lock"}) {
  const common={width:18,height:18,viewBox:"0 0 24 24",fill:"none",stroke:"currentColor",strokeWidth:1.7,strokeLinecap:"round" as const,strokeLinejoin:"round" as const, "aria-hidden":true as const};
  return <svg {...common}>{name==="user"?<><circle cx="12" cy="8" r="3.5"/><path d="M5 20c.7-3.5 3-5.2 7-5.2s6.3 1.7 7 5.2"/></>:name==="mail"?<><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/></>:<><rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></>}</svg>;
}
function GoogleIcon(){return <svg width="19" height="19" viewBox="0 0 48 48" aria-hidden="true"><path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9 3.5l6.7-6.7C35.6 2.4 30.3 0 24 0 14.6 0 6.5 5.4 2.5 13.3l7.8 6.1C12.2 13.2 17.6 9.5 24 9.5Z"/><path fill="#4285F4" d="M46.1 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.4c-.6 2.9-2.2 5.3-4.6 6.9l7.4 5.7c4.3-4 6.9-9.9 6.9-17.1Z"/><path fill="#FBBC05" d="M10.3 28.6a14.5 14.5 0 0 1 0-9.2l-7.8-6.1a24 24 0 0 0 0 21.4l7.8-6.1Z"/><path fill="#34A853" d="M24 48c6.5 0 12-2.1 16-5.8l-7.4-5.7c-2.1 1.4-4.8 2.3-8.6 2.3-6.4 0-11.8-3.7-13.7-9.1l-7.8 6.1C6.5 43.6 14.6 48 24 48Z"/></svg>}
function AppleIcon(){return <svg width="19" height="19" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M16.7 12.8c0-2.2 1.8-3.3 1.9-3.4a4.1 4.1 0 0 0-3.2-1.7c-1.4-.1-2.7.8-3.4.8s-1.8-.8-3-.8a4.5 4.5 0 0 0-3.8 2.3c-1.6 2.8-.4 7 1.1 9.3.7 1.1 1.5 2.3 2.6 2.2 1-.1 1.4-.7 2.7-.7s1.7.7 2.8.7 1.8-1.1 2.5-2.2a9.8 9.8 0 0 0 1.2-2.5 3.9 3.9 0 0 1-2.4-4Zm-2.2-6.5a4 4 0 0 0 .9-2.9 4.2 4.2 0 0 0-2.7 1.4 3.8 3.8 0 0 0-.9 2.8 3.5 3.5 0 0 0 2.7-1.3Z"/></svg>}
function EyeIcon({visible}:{visible:boolean}){return <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>{visible&&<path d="m4 4 16 16"/>}</svg>}

export function AuthScreen() {
  const { signIn, signUp } = useAuth();
  const [mode,setMode]=useState<"signin"|"signup"|"reset">("signin");
  const [fullName,setFullName]=useState("");
  const [email,setEmail]=useState("");
  const [password,setPassword]=useState("");
  const [confirmPassword,setConfirmPassword]=useState("");
  const [showPassword,setShowPassword]=useState(false);
  const [showConfirm,setShowConfirm]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState<string|null>(null);
  const [notice,setNotice]=useState<string|null>(null);

  async function handleSubmit(event:FormEvent){
    event.preventDefault();if(busy)return;setError(null);setNotice(null);
    if(mode==="signup"&&password!==confirmPassword){setError("Les deux mots de passe ne correspondent pas.");return;}
    setBusy(true);
    try{
      if(mode==="reset"){
        const {error}=await supabase.auth.resetPasswordForEmail(email,{redirectTo:`${window.location.origin}/reset-password`});
        if(error)throw error;
        setNotice("Si cette adresse possède un compte, un lien de réinitialisation vient de lui être envoyé.");
      }else if(mode==="signin"){await signIn(email,password);}
      else{
        const outcome=await signUp(fullName.trim(),email,password);
        if(outcome==="check_email"){setNotice("Compte créé. Vérifiez votre boîte mail pour confirmer votre adresse.");setMode("signin");}
      }
    }catch(err){setError(err instanceof Error?err.message:"Une erreur est survenue.");}
    finally{setBusy(false);}
  }
  async function oauth(provider:"google"|"apple"){
    setError(null);setBusy(true);
    try{const {error}=await supabase.auth.signInWithOAuth({provider,options:{redirectTo:window.location.origin}});if(error)throw error;}
    catch(err){setError(err instanceof Error?err.message:"Connexion sociale indisponible.");setBusy(false);}
  }
  function changeMode(next:"signin"|"signup"|"reset"){
    setMode(next);setError(null);setNotice(null);setPassword("");setConfirmPassword("");setShowPassword(false);setShowConfirm(false);
  }
  return <main className="auth-shell">
    <header className="auth-topbar"><a className="auth-brand" href="/" aria-label="Harmonia accueil"><span className="brand-mark">✧</span><span><b>HARMONIA</b><small>ATLAS</small></span></a><div className="auth-top-actions"><span>FR</span><span aria-hidden="true">ⓘ</span></div></header>
    <section className="auth-layout">
      <div className="auth-story"><div className="atlas-orb" aria-hidden="true"><span/><i/><b/></div><p className="auth-eyebrow">HARMONIA</p><h1>ATLAS</h1><h2>Intelligence in Harmony</h2><p className="auth-description">L'intelligence artificielle au service de vos missions<br className="desktop-only"/> et de la gestion d'équipe.</p></div>
      <div className="auth-form-side"><form onSubmit={handleSubmit} className="auth-card">
        {mode!=="reset"?<div className="auth-tabs"><button type="button" onClick={()=>changeMode("signin")} className={mode==="signin"?"active":""}>Connexion</button><button type="button" onClick={()=>changeMode("signup")} className={mode==="signup"?"active":""}>Créer un compte</button></div>:<div className="auth-reset-heading"><h2>Réinitialiser le mot de passe</h2><p>Saisissez l’adresse e-mail de votre compte. Nous vous enverrons un lien sécurisé.</p></div>}
        {mode==="signup"&&<><label className="auth-label" htmlFor="fullName">Nom complet</label><div className="auth-input-wrap"><FieldIcon name="user"/><input id="fullName" type="text" required autoComplete="name" placeholder="Votre nom complet" value={fullName} onChange={e=>setFullName(e.target.value)}/></div></>}
        <label className="auth-label" htmlFor="email">Adresse e-mail</label><div className="auth-input-wrap"><FieldIcon name="mail"/><input id="email" type="email" required autoComplete="email" placeholder="Ex: nom@exemple.com" value={email} onChange={e=>setEmail(e.target.value)}/></div>
        {mode!=="reset"&&<><label className="auth-label" htmlFor="password">Mot de passe</label><div className="auth-input-wrap"><FieldIcon name="lock"/><input id="password" type={showPassword?"text":"password"} required minLength={8} autoComplete={mode==="signin"?"current-password":"new-password"} placeholder="Votre mot de passe" value={password} onChange={e=>setPassword(e.target.value)}/><button type="button" className="password-toggle" onClick={()=>setShowPassword(v=>!v)} aria-label={showPassword?"Masquer le mot de passe":"Afficher le mot de passe"}><EyeIcon visible={showPassword}/></button></div></>}
        {mode==="signup"&&<><label className="auth-label" htmlFor="confirmPassword">Confirmer le mot de passe</label><div className="auth-input-wrap"><FieldIcon name="lock"/><input id="confirmPassword" type={showConfirm?"text":"password"} required minLength={8} autoComplete="new-password" placeholder="Confirmez votre mot de passe" value={confirmPassword} onChange={e=>setConfirmPassword(e.target.value)}/><button type="button" className="password-toggle" onClick={()=>setShowConfirm(v=>!v)} aria-label={showConfirm?"Masquer la confirmation":"Afficher la confirmation"}><EyeIcon visible={showConfirm}/></button></div></>}
        {mode==="signin"&&<button type="button" className="forgot-link" onClick={()=>changeMode("reset")}>Mot de passe oublié ?</button>}
        {error&&<div className="error-banner" role="alert">{error}</div>}{notice&&<div className="auth-notice" role="status">{notice}</div>}
        <button type="submit" className="auth-submit" disabled={busy}>{busy?"Un instant…":mode==="signin"?"Se connecter":mode==="signup"?"Créer mon compte":"Envoyer le lien de réinitialisation"}</button>
        {mode==="reset"&&<button type="button" className="auth-back" onClick={()=>changeMode("signin")}>Retour à la connexion</button>}
        {mode!=="reset"&&<><div className="auth-divider"><span>Ou continuer avec</span></div><div className="auth-social"><button type="button" onClick={()=>oauth("google")} disabled={busy}><GoogleIcon/> Google</button><button type="button" onClick={()=>oauth("apple")} disabled={busy}><AppleIcon/> Apple</button></div></>}
        <p className="auth-legal">Besoin d'aide ?<br/><span>Conditions d'utilisation&nbsp; · &nbsp;Politique de confidentialité</span></p>
      </form></div>
    </section>
  </main>;
}
