"use client";

import { Button } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import { NewProjectModal, NewTeamModal } from "@/components/shell/AppShell";
import { Empty, LoadError, Loading, Page } from "@/components/ui";
import { useProjects } from "@/lib/queries";
import { useCan, useCurrentTeam } from "@/lib/team";

export default function ProjectsHome() {
  const router = useRouter();
  const { team, loading, setTeam, error, retry } = useCurrentTeam();
  const can = useCan();
  const { data: projects, isPending, isLoadingError, error: projectsError, refetch } = useProjects(team?.id);
  const [creating, setCreating] = useState<"team" | "project" | null>(null);
  const first = projects?.find((p) => p.status === "active");
  useEffect(() => {
    if (first) router.replace(`/projects/${first.id}`);
  }, [first, router]);

  if (loading || (team && isPending) || first) return <Loading />;
  if (error) return <LoadError error={error} onRetry={retry} />;
  if (isLoadingError) return <LoadError error={projectsError} onRetry={() => void refetch()} />;
  return (
    <Page>
      <div className="card">
        {!team ? (
          <Empty icon="users" title={t("team.notInAny")}>
            {can.createTeam ? t("team.createNote") : t("team.askToJoin")}
            {can.createTeam && (
              <div style={{ marginTop: 12 }}>
                <Button type="primary" onClick={() => setCreating("team")}>
                  {t("team.new")}
                </Button>
              </div>
            )}
          </Empty>
        ) : (
          <Empty title={t("project.none", { name: team.name })}>
            {can.configFlow ? t("project.newNote") : t("project.waitCreate")}
            {can.configFlow && (
              <div style={{ marginTop: 12 }}>
                <Button type="primary" onClick={() => setCreating("project")}>
                  {t("project.new")}
                </Button>
              </div>
            )}
          </Empty>
        )}
      </div>
      {creating === "team" && <NewTeamModal onClose={() => setCreating(null)} onCreated={(t) => setTeam(t.id)} />}
      {creating === "project" && team && <NewProjectModal team={team} onClose={() => setCreating(null)} />}
    </Page>
  );
}
