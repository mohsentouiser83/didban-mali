import { afterEach, describe, expect, it, vi } from "vitest";

class MockBroadcastChannel {
  static instances: MockBroadcastChannel[] = [];
  private listeners = new Set<(event: MessageEvent) => void>();

  constructor(public readonly name: string) {
    MockBroadcastChannel.instances.push(this);
  }

  addEventListener(_type: string, listener: (event: MessageEvent) => void) {
    this.listeners.add(listener);
  }

  removeEventListener(_type: string, listener: (event: MessageEvent) => void) {
    this.listeners.delete(listener);
  }

  postMessage(data: unknown) {
    for (const instance of MockBroadcastChannel.instances) {
      if (instance.name !== this.name) continue;
      for (const listener of instance.listeners) {
        listener({ data } as MessageEvent);
      }
    }
  }
}

describe("tab-sync", () => {
  afterEach(() => {
    MockBroadcastChannel.instances = [];
    vi.unstubAllGlobals();
    vi.resetModules();
  });

  it("matches exact, child, and parent resource paths regardless of query params", async () => {
    const { pathsMatchForSync } = await import("./tab-sync");

    expect(
      pathsMatchForSync(
        "/companies/c1/accounting/accounts?limit=100",
        "/companies/c1/accounting/accounts",
      ),
    ).toBe(true);
    expect(
      pathsMatchForSync(
        "/companies/c1/commercial/counterparties?active_only=true",
        "/companies/c1/commercial/counterparties/party-1",
      ),
    ).toBe(true);
    expect(
      pathsMatchForSync(
        "/companies/c1/accounting/accounts",
        "/companies/c1/accounting/journals",
      ),
    ).toBe(false);
    expect(
      pathsMatchForSync(
        "/companies/c1/accounting/accounts",
        "/companies/c2/accounting/accounts",
      ),
    ).toBe(false);
  });

  it("refreshes matching subscribers on other-tab mutations and ignores same-tab broadcasts", async () => {
    vi.stubGlobal("BroadcastChannel", MockBroadcastChannel);
    const { broadcastMutation, subscribeTabSync } = await import("./tab-sync");

    const onAccountInvalidate = vi.fn();
    const onItemInvalidate = vi.fn();
    const unsubAcc = subscribeTabSync("/companies/c1/accounting/accounts?limit=100", onAccountInvalidate);
    const unsubItem = subscribeTabSync("/companies/c1/inventory/items", onItemInvalidate);

    // Same-tab broadcast should be ignored
    broadcastMutation("/companies/c1/accounting/accounts");
    expect(onAccountInvalidate).not.toHaveBeenCalled();

    // Simulate another tab posting a mutation
    const remoteTab = new MockBroadcastChannel("didban-entity-sync");
    remoteTab.postMessage({
      type: "mutation",
      path: "/companies/c1/accounting/accounts",
      senderId: "other-tab",
    });

    expect(onAccountInvalidate).toHaveBeenCalledTimes(1);
    expect(onItemInvalidate).not.toHaveBeenCalled();

    unsubAcc();
    unsubItem();
  });
});
