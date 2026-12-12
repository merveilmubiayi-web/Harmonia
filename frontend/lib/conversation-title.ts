export function displayConversationTitle(rawTitle: string | null | undefined): string {
  const title = (rawTitle || "").trim();
  if (!title || /^(conversation|nouvelle conversation|conversation récente)$/i.test(title)) {
    return "Conversation récente";
  }
  if (/^bonjour[.!?…]*$/i.test(title)) return "Bonjour";
  if (/\b(créer|crée|création|développer|développe|concevoir|construire)\b/i.test(title) &&
      /\b(application|app|logiciel|plateforme)\b/i.test(title)) {
    return "Création d'application";
  }
  return title;
}
