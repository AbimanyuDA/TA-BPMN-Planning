import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "@/test/setup";
import { ApiError } from "./errors";
import { request } from "./client";

const url = (path: string) => `/api/v1${path}`;

describe("request", () => {
  it("returns parsed JSON on success", async () => {
    server.use(http.get(url("/health"), () => HttpResponse.json({ status: "ok", neo4j: "up" })));

    await expect(request("/health")).resolves.toEqual({ status: "ok", neo4j: "up" });
  });

  it("returns undefined for 204", async () => {
    server.use(http.delete(url("/projects/p1"), () => new HttpResponse(null, { status: 204 })));

    await expect(request("/projects/p1", { method: "DELETE" })).resolves.toBeUndefined();
  });

  it("sends JSON bodies with the right header", async () => {
    let received: unknown;
    let contentType: string | null = null;
    server.use(
      http.post(url("/projects"), async ({ request: req }) => {
        received = await req.json();
        contentType = req.headers.get("content-type");
        return HttpResponse.json({ id: "p1" }, { status: 201 });
      }),
    );

    await request("/projects", { method: "POST", json: { name: "ERP" } });

    expect(received).toEqual({ name: "ERP" });
    expect(contentType).toBe("application/json");
  });

  it("turns the error envelope into an ApiError", async () => {
    server.use(
      http.post(url("/projects"), () =>
        HttpResponse.json(
          {
            error: {
              code: "PROJECT_EXISTS",
              message: "This folder is already registered.",
              details: { project_id: "p9" },
            },
          },
          { status: 409 },
        ),
      ),
    );

    const error = await request("/projects", { method: "POST", json: {} }).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 409,
      code: "PROJECT_EXISTS",
      message: "This folder is already registered.",
      details: { project_id: "p9" },
    });
  });

  it("explains a response that is not the envelope", async () => {
    server.use(http.get(url("/health"), () => new HttpResponse("<h1>Not found</h1>", { status: 404 })));

    const error = await request("/health").catch((e: unknown) => e);

    expect(error).toMatchObject({ status: 404, code: "HTTP_404" });
  });

  it("treats an empty 5xx from the dev proxy as an unreachable backend", async () => {
    server.use(http.get(url("/health"), () => new HttpResponse(null, { status: 500 })));

    const error = await request("/health").catch((e: unknown) => e);

    expect(error).toMatchObject({ status: 0, code: "NETWORK" });
  });

  it("reports an unreachable backend as NETWORK", async () => {
    server.use(http.get(url("/health"), () => HttpResponse.error()));

    const error = await request("/health").catch((e: unknown) => e);

    expect(error).toMatchObject({ status: 0, code: "NETWORK" });
  });
});
