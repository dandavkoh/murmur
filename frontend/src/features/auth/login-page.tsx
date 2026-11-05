import { CircleAlert, Info } from "lucide-react";
import * as m from "motion/react-m";
import { type FormEvent, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useLocation, useNavigate } from "react-router";
import { AuroraBackground } from "../../components/ui/aurora-background";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { Reveal } from "../../components/ui/motion";
import { WaveMark } from "../../components/ui/wave-mark";
import { ApiError } from "../../lib/api";
import { cx } from "../../lib/cx";
import { useLogin, useMe } from "./auth";

/** Failures on our side (not a wrong input) get the calmer warning tone. */
const SERVER_SIDE_CODES = new Set(["too_many_attempts", "directory_unavailable", "network"]);

export function LoginPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const me = useMe();
  const login = useLogin();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const passwordRef = useRef<HTMLInputElement>(null);
  const expired = (location.state as { expired?: boolean } | null)?.expired === true;

  if (me.isSuccess && !login.isPending) return <Navigate to="/" replace />;

  const error = login.error instanceof ApiError ? login.error : null;
  const serverSide = error !== null && SERVER_SIDE_CODES.has(error.code);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    login.mutate(
      { username, password },
      {
        onSuccess: () => void navigate("/", { replace: true }),
        onError: () => {
          setPassword("");
          passwordRef.current?.focus();
        },
      },
    );
  };

  return (
    <div className="relative isolate grid min-h-dvh place-items-center px-4 py-10">
      <AuroraBackground />
      <main className="w-full max-w-sm space-y-8">
        <div className="flex flex-col items-center gap-4 text-center">
          <WaveMark animated className="h-14 w-20" />
          <m.h1
            // Slide only: an opacity fade would hold back the largest paint of the page.
            initial={{ y: 12 }}
            animate={{ y: 0 }}
            transition={{ duration: 0.5, ease: "easeOut" }}
            className="text-aurora font-display text-5xl font-extrabold tracking-tight"
          >
            Murmur
          </m.h1>
          <Reveal index={4}>
            <p className="text-muted">{t("app.tagline")}</p>
          </Reveal>
        </div>

        <Reveal index={6}>
          <Card variant="aurora" className="bg-surface/80 p-6 backdrop-blur-xl">
            <form onSubmit={handleSubmit} className="space-y-4" noValidate>
              <h2 className="font-display text-title font-bold">{t("auth.title")}</h2>

              {expired && !error && (
                <p role="status" className="flex items-start gap-2 text-sm text-muted">
                  <Info className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
                  {t("errors.session_invalid")}
                </p>
              )}

              <Input
                label={t("auth.username")}
                hint={t("auth.usernameHint")}
                name="username"
                autoComplete="username"
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
              />
              <Input
                ref={passwordRef}
                label={t("auth.password")}
                name="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />

              {error && (
                <p
                  role="alert"
                  className={cx(
                    "flex items-start gap-2 rounded-control border px-3 py-2.5 text-sm",
                    serverSide
                      ? "border-warning/50 bg-warning/10"
                      : "border-danger/50 bg-danger/10",
                  )}
                >
                  <CircleAlert
                    className={cx(
                      "mt-0.5 size-4 shrink-0",
                      serverSide ? "text-warning" : "text-danger",
                    )}
                    aria-hidden
                  />
                  {error.userMessage}
                </p>
              )}

              <Button
                type="submit"
                size="lg"
                className="w-full"
                loading={login.isPending}
                disabled={!username.trim() || !password}
              >
                {t("auth.submit")}
              </Button>
            </form>
          </Card>
        </Reveal>
      </main>
    </div>
  );
}
