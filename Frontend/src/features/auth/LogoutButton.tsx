import { useState } from "react";
import { LogOut } from "lucide-react";
import { useNavigate } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import { useAuthStore } from "../../stores/auth";
import { Button } from "../../components/ui/Button";

/** POST /api/v1/auth/logout, then back to /login. */
export function LogoutButton() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const logout = useAuthStore((s) => s.logout);
  const [busy, setBusy] = useState(false);

  const onClick = async () => {
    setBusy(true);
    try {
      await logout();
    } finally {
      setBusy(false);
      navigate({ to: "/login" });
    }
  };

  return (
    <Button type="button" variant="ghost" size="sm" onClick={onClick} disabled={busy}>
      <LogOut className="h-4 w-4" aria-hidden="true" />
      {busy ? t("auth.loggingOut") : t("auth.logout")}
    </Button>
  );
}
