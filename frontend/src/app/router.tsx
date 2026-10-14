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
      { path: "*", element: <NotFoundPage /> },
    ],
  },
]);
