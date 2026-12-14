import { useRef, useState, type FormEvent } from "react";
import { Turnstile, type TurnstileInstance } from "@marsidev/react-turnstile";
import { auth, captchaKey } from "./api";
import { Button } from "./ui/button";
import { Notice } from "./ui/parts";
export function Login() {
  const [email, setEmail] = useState(""),
    [code, setCode] = useState(""),
    [sent, setSent] = useState(false);
  const [captcha, token] = useState(""),
    [pending, busy] = useState(false),
    [error, fail] = useState("");
  const widget = useRef<TurnstileInstance>(null);
  async function submit(event: FormEvent, google = false) {
    event.preventDefault();
    if (!auth || pending) return;
    fail("");
    busy(true);
    try {
      const options = { captchaToken: captcha };
      const result = google
        ? await auth.auth.signInWithOAuth({
            provider: "google",
            options: { redirectTo: location.origin + "/" },
          })
        : sent
          ? await auth.auth.verifyOtp({
              email,
              token: code.trim(),
              type: "email",
              options,
            })
          : await auth.auth.signInWithOtp({
              email,
              options: { ...options, shouldCreateUser: false },
            });
      if (result.error) throw result.error;
      if (!google) setSent(true);
    } catch {
      fail(
        sent
          ? "Le code est invalide ou expiré. Demandez un nouveau code."
          : "Connexion impossible. Vérifiez votre adresse ou réessayez plus tard.",
      );
    } finally {
      busy(false);
      token("");
      widget.current?.reset();
    }
  }
  return (
    <main className="shell login">
      <div className="intro">
        <img src="/voyage.svg" alt="" />
        <h1>Vos livres, à voix haute.</h1>
        <p>
          Importez un EPUB, choisissez une voix et retrouvez votre dernière
          phrase sur tous vos appareils.
        </p>
      </div>
      <form onSubmit={submit} className="panel flow">
        <h2>Accéder à ma bibliothèque</h2>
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
                readOnly={sent}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>
            {sent && (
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
            <Turnstile
              ref={widget}
              siteKey={captchaKey}
              options={{ size: "compact", language: "fr" }}
              onSuccess={token}
              onExpire={() => token("")}
              onError={() =>
                fail("La vérification anti-robot a échoué. Rechargez la page.")
              }
            />
            <Notice error={error} />
            <Button disabled={!captcha || pending}>
              {sent ? "Se connecter" : "Recevoir un code"}
            </Button>
            {sent ? (
              <Button
                variant="ghost"
                type="button"
                onClick={() => {
                  setSent(false);
                  setCode("");
                  fail("");
                }}
              >
                Demander un autre code
              </Button>
            ) : (
              <Button
                type="button"
                variant="quiet"
                disabled={pending}
                onClick={(e) => submit(e, true)}
              >
                Continuer avec Google
              </Button>
            )}
          </>
        )}
      </form>
    </main>
  );
}
