import { Alert } from "@/components/ui/Alert";
import { useHealth } from "@/lib/api/queries";
import { t } from "@/messages/en";

/** Says plainly which piece is down, so a failing page is never a mystery. */
export function HealthBanner() {
  const health = useHealth();

  if (health.isError) {
    return (
      <Alert tone="error" title={t.health.backendDownTitle} className="mb-6">
        {t.health.backendDownBody}
      </Alert>
    );
  }
  if (health.data?.neo4j === "auth_failed") {
    return (
      <Alert tone="error" title={t.health.neo4jAuthTitle} className="mb-6">
        {t.health.neo4jAuthBody}
      </Alert>
    );
  }
  if (health.data?.neo4j === "down") {
    return (
      <Alert tone="error" title={t.health.neo4jDownTitle} className="mb-6">
        {t.health.neo4jDownBody}
      </Alert>
    );
  }
  return null;
}
