import { createBrowserRouter } from "react-router";
import { AppLayout } from "@/components/layout/AppLayout";
import { NewProjectPage } from "@/features/projects/NewProjectPage";
import { ProjectPage } from "@/features/projects/ProjectPage";
import { ProjectsPage } from "@/features/projects/ProjectsPage";
import { NotFoundPage } from "./NotFoundPage";

export const router = createBrowserRouter([
  {
    element: <AppLayout />,
    children: [
      { index: true, element: <ProjectsPage /> },
      { path: "projects/new", element: <NewProjectPage /> },
      { path: "projects/:projectId", element: <ProjectPage /> },
      {
        path: "projects/:projectId/levels/:level",
        lazy: async () => ({ Component: (await import("@/features/processes/LevelPage")).LevelPage }),
      },
      {
        // bpmn-js is large, so the editor page loads on demand.
        path: "processes/:processId",
        lazy: async () => ({ Component: (await import("@/features/processes/ProcessPage")).ProcessPage }),
      },
      {
        path: "processes/:processId/mapping",
        lazy: async () => ({ Component: (await import("@/features/mapping/MappingPage")).MappingPage }),
      },
      {
        path: "plans/:planId",
        lazy: async () => ({ Component: (await import("@/features/plans/PlanPage")).PlanPage }),
      },
      {
        path: "projects/:projectId/code",
        lazy: async () => ({ Component: (await import("@/features/code/CodePage")).CodePage }),
      },
      {
        path: "project-plans/:planId",
        lazy: async () => ({ Component: (await import("@/features/plans/ProjectPlanPage")).ProjectPlanPage }),
      },
      {
        // Temporary: an E3 evaluation of the project against an LLM reference implementation.
        path: "projects/:projectId/eval/:reportId",
        lazy: async () => ({ Component: (await import("@/features/evaluation/EvaluationPage")).EvaluationPage }),
      },
      {
        // Temporary: E1-S, E2-S and E3-S on the stack case study (M15).
        path: "projects/:projectId/eval-stack",
        lazy: async () => ({ Component: (await import("@/features/evaluation/stack/StackEvalPage")).StackEvalPage }),
      },
      {
        // With the activity graph against without it, on the same case study (M23).
        path: "projects/:projectId/eval-graph",
        lazy: async () => ({ Component: (await import("@/features/evaluation/graph/GraphComparePage")).GraphComparePage }),
      },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
]);
