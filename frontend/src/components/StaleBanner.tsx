// Avviso mostrato quando un aggiornamento automatico fallisce: i dati restano
// visibili, ma l'utente deve sapere che non sono piu' attuali.
export function StaleBanner({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <p
      role="alert"
      className="mb-4 rounded-md border-l-4 border-amber-400 bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-900/20 dark:text-amber-200"
    >
      Aggiornamento non riuscito, i dati mostrati potrebbero essere vecchi ({error}).
    </p>
  );
}
