import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/Button";
import { t } from "@/messages/en";

export function NotFoundPage() {
  return (
    <>
      <PageHeader back={{ label: t.nav.allProjects, to: "/" }} title={t.notFound.title} description={t.notFound.body} />
      <Button to="/" variant="secondary">
        {t.project.backToList}
      </Button>
    </>
  );
}
