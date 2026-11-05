import { afterEach, vi } from "vitest";
import { ApiError, api, NetworkError, setUnauthorizedHandler } from "./api";
import "./i18n";

const reply = (status: number, body?: unknown) =>
  vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(
      async () => new Response(body === undefined ? null : JSON.stringify(body), { status }),
    );

afterEach(() => vi.restoreAllMocks());

describe("api", () => {
  it("returns parsed JSON and prefixes /api", async () => {
    const spy = reply(200, { status: "ok" });
    await expect(api("/health")).resolves.toEqual({ status: "ok" });
    expect(spy.mock.calls[0]?.[0]).toBe("/api/health");
  });

  it("maps detail.code to a translated message", async () => {
    reply(404, { detail: { code: "meeting_not_found", message: "Nicht da" } });
    const err = await api("/x").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe("meeting_not_found");
    expect((err as ApiError).userMessage).toBe("Meeting not found.");
  });

  it("falls back to the server message for unknown codes", async () => {
    reply(400, { detail: { code: "brand_new", message: "Neu" } });
    const err = (await api("/x").catch((e: unknown) => e)) as ApiError;
    expect(err.userMessage).toBe("Neu");
  });

  it("calls the unauthorized handler on 401 except for login", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    reply(401, { detail: { code: "session_invalid", message: "x" } });
    await api("/meetings").catch(() => {});
    await api("/auth/login").catch(() => {});
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("treats a code-less 5xx (proxy without backend) as unreachable", async () => {
    reply(502);
    await expect(api("/x")).rejects.toBeInstanceOf(NetworkError);
    reply(503, { detail: { code: "directory_unavailable", message: "x" } });
    const err = (await api("/x").catch((e: unknown) => e)) as ApiError;
    expect(err.code).toBe("directory_unavailable");
  });

  it("throws NetworkError when fetch fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("down"));
    await expect(api("/x")).rejects.toBeInstanceOf(NetworkError);
  });
});
