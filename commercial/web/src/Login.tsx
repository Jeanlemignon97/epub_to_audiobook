import { useRef, useState, type FormEvent } from "react";
import { Turnstile, type TurnstileInstance } from "@marsidev/react-turnstile";
import {
  auth,
  authTrial,
  inviteOnly,
  linkLogin,
  captchaKey,
  r2Pilot,
} from "./api";
import { Button } from "./ui/button";
import { Notice } from "./ui/parts";
export function Login({ linkFailed }: { linkFailed: boolean }) {
  const [email, setEmail] = useState(""),
    [code, setCode] = useState(""),
    [sent, setSent] = useState(false);
  const [captcha, token] = useState(""),
    [pending, busy] = useState(false),
    [error, fail] = useState(
      linkFailed
        ? "Lien expiré ou ouvert dans un autre navigateur. Demandez un nouveau lien ici."
        : "",
    );
  const widget = useRef<TurnstileInstance>(null);
  const submitting = useRef(false);
  async function submit(event: FormEvent, google = false) {
    event.preventDefault();
    if (
      !auth ||
      submitting.current ||
      (linkLogin && sent) ||
      (!google && captchaKey && !captcha)
    )
      return;
    submitting.current = true;
    fail("");
    busy(true);
    try {
      const options = captcha ? { captchaToken: captcha } : {};
      const result = google
        ? await auth.auth.signInWithOAuth({
            provider: "google",
            options: { redirectTo: location.origin + "/" },
          })
        : sent
          ? await auth.auth.verifyOtp({
              email: email.trim(),
              token: code.trim(),
              type: "email",
              options,
            })
          : await auth.auth.signInWithOtp({
              email: email.trim(),
              options: {
                ...options,
                shouldCreateUser: authTrial && !inviteOnly,
                emailRedirectTo: location.origin + "/",
              },
            });
      if (result.error?.status === 429) {
        fail(
          "Trop de demandes. Vérifiez vos e-mails et patientez avant de réessayer.",
        );
        return;
      }
      if (authTrial && result.error?.code === "email_address_not_authorized") {
        fail("Pour cet essai, utilisez l’adresse de votre compte Supabase.");
        return;
      }
      if (result.error) throw result.error;
      if (!google) setSent(true);
    } catch {
      fail(
        sent
          ? "Le code est invalide ou expiré. Demandez un nouveau code."
          : "Connexion impossible. Vérifiez votre adresse ou réessayez plus tard.",
      );
    } finally {
      submitting.current = false;
      busy(false);
      token("");
      widget.current?.reset();
    }
  }
  return (
    <main className="shell login">
      <div className="intro">
        <img src="/voyage.svg" width={430} height={280} alt="" />
        <h1>Vos livres, à voix haute.</h1>
        <p>
          {r2Pilot
            ? "Vos textes, couvertures et pistes audio sont stockés dans un espace privé sur Cloudflare R2 en Union européenne."
            : authTrial
              ? "Importez un EPUB et reprenez votre écoute dans votre bibliothèque privée sur cet ordinateur."
              : "Importez un EPUB, choisissez une voix et retrouvez votre dernière phrase sur tous vos appareils."}
        </p>
      </div>
      <form onSubmit={submit} className="panel flow">
        <h2>Accéder à ma bibliothèque</h2>
        {inviteOnly && !sent && (
          <>
            {auth && (
              <Button
                type="button"
                disabled={pending}
                onClick={(e) => submit(e, true)}
              >
                Continuer avec Google
              </Button>
            )}
            <Button
              type="button"
              variant="quiet"
              disabled={pending}
              onClick={() => {
                location.hash = "demo";
              }}
            >
              Écouter la démo sans compte
            </Button>
            <p>
              Écoutez la démo gratuitement. Avec votre compte Google, vous
              pouvez demander à convertir vos propres livres gratuitement
              pendant la bêta.
            </p>
          </>
        )}
        {!auth ? (
          <p role="alert">La connexion n’est pas encore configurée.</p>
        ) : (
          <>
            <label>
              Adresse e-mail
              <input
                type="email"
                autoComplete="email"
                required
                readOnly={sent || pending}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>
            {linkLogin && (
              <p role="status">
                {sent
                  ? "Consultez vos e-mails. Ouvrez le dernier lien reçu dans ce navigateur sur cet appareil."
                  : inviteOnly
                    ? "Lien par e-mail réservé aux membres de l’équipe."
                    : "Utilisez l’adresse de votre compte Supabase. Le premier lien crée votre compte Liséo."}
              </p>
            )}
            {sent && !linkLogin && (
              <label>
                Code reçu par e-mail
                <input
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  value={code}
                  required
                  onChange={(e) => setCode(e.target.value)}
                />
              </label>
            )}
            {captchaKey && (
              <Turnstile
                ref={widget}
                siteKey={captchaKey}
                options={{ size: "compact", language: "fr" }}
                onSuccess={token}
                onExpire={() => token("")}
                onError={() =>
                  fail(
                    "La vérification anti-robot a échoué. Rechargez la page.",
                  )
                }
              />
            )}
            <Notice error={error} />
            {!(linkLogin && sent) && (
              <Button disabled={(!linkLogin && !captcha) || pending}>
                {pending
                  ? "Connexion en cours…"
                  : linkLogin
                    ? "Recevoir un lien de connexion"
                    : sent
                      ? "Se connecter"
                      : "Recevoir un code"}
              </Button>
            )}
            {sent ? (
              <Button
                variant="ghost"
                type="button"
                disabled={pending}
                onClick={() => {
                  setSent(false);
                  setCode("");
                  fail("");
                }}
              >
                {linkLogin
                  ? "Changer d’adresse ou demander un autre lien"
                  : "Demander un autre code"}
              </Button>
            ) : (
              !linkLogin && (
                <Button
                  type="button"
                  variant="quiet"
                  disabled={pending}
                  onClick={(e) => submit(e, true)}
                >
                  Continuer avec Google
                </Button>
              )
            )}
          </>
        )}
      </form>
    </main>
  );
}
