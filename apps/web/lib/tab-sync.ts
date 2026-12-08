import { randomId } from "@/lib/random-id";

const CHANNEL_NAME = "didban-entity-sync";
const TAB_ID = randomId();

interface MutationMessage {
  type: "mutation";
  path: string;
  senderId: string;
}

let sharedChannel: BroadcastChannel | null = null;

function getChannel(): BroadcastChannel | null {
  if (typeof BroadcastChannel === "undefined") return null;
  if (!sharedChannel) sharedChannel = new BroadcastChannel(CHANNEL_NAME);
  return sharedChannel;
}

function normalizePath(path: string): string {
  const clean = path.split("?")[0] ?? path;
  return clean.length > 1 && clean.endsWith("/") ? clean.slice(0, -1) : clean;
}

/** Returns true when a mutated API path may affect a cached/observed resource path. */
export function pathsMatchForSync(resourcePath: string, mutatedPath: string): boolean {
  const resource = normalizePath(resourcePath);
  const mutated = normalizePath(mutatedPath);
  if (!resource || !mutated) return false;
  return (
    resource === mutated ||
    mutated.startsWith(`${resource}/`) ||
    resource.startsWith(`${mutated}/`)
  );
}

/** Notifies other open browser tabs that a mutation succeeded on `path`. */
export function broadcastMutation(path: string): void {
  try {
    const channel = getChannel();
    if (!channel) return;
    const message: MutationMessage = {
      type: "mutation",
      path: normalizePath(path),
      senderId: TAB_ID,
    };
    channel.postMessage(message);
  } catch {
    // Ignore closed/unsupported channel errors.
  }
}

/** Subscribes to mutation notifications from other tabs matching `resourcePath`. */
export function subscribeTabSync(
  resourcePath: string | null,
  onInvalidate: () => void,
): () => void {
  if (!resourcePath) return () => {};
  const channel = getChannel();
  if (!channel) return () => {};

  const handler = (event: MessageEvent<MutationMessage>) => {
    const data = event.data;
    if (
      !data ||
      data.type !== "mutation" ||
      data.senderId === TAB_ID ||
      typeof data.path !== "string"
    ) {
      return;
    }
    if (pathsMatchForSync(resourcePath, data.path)) {
      onInvalidate();
    }
  };

  channel.addEventListener("message", handler);
  return () => channel.removeEventListener("message", handler);
}
