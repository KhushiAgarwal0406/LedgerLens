import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";
import { WorkspaceProvider } from "../lib/workspace";
import { fixtures } from "./fixtures";

export type Handler = (url: URL, init?: RequestInit) => unknown | Promise<unknown>;

/** Install a fetch mock. Handlers are matched by exact pathname (without /api). */
export function mockApi(overrides: Record<string, Handler> = {}) {
  const calls: { path: string; params: URLSearchParams; method: string; body?: unknown }[] = [];
  const handlers: Record<string, Handler> = {
    "/datasets": () => fixtures.datasets,
    "/models": () => fixtures.models,
    ...overrides,
  };
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://test");
    const path = url.pathname.replace(/^\/api/, "");
    calls.push({ path, params: url.searchParams, method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const h = handlers[path] ?? Object.entries(handlers).find(([k]) => k.endsWith("*") && path.startsWith(k.slice(0, -1)))?.[1];
    if (!h) return new Response(JSON.stringify({ error: { code: "not_found", message: `no mock for ${path}` } }), { status: 404 });
    const out = await h(url, init);
    if (out instanceof Response) return out;
    return new Response(out === undefined ? null : JSON.stringify(out), { status: out === undefined ? 204 : 200 });
  });
  vi.stubGlobal("fetch", fn);
  return calls;
}

export function renderPage(ui: ReactElement, { route = "/", path = "*" }: { route?: string; path?: string } = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[route]}>
        <WorkspaceProvider>
          <Routes><Route path={path} element={ui} /></Routes>
        </WorkspaceProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
