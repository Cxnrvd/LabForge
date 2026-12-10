import type { api } from "@/lib/api/client";

type BuildPreflight = Awaited<ReturnType<typeof api.buildPreflight>>;

export interface ProviderProblem {
  tone: "destructive" | "warning";
  message: string;
}

/**
 * The one thing most likely to stop a build on this provider, or null when the host looks ready.
 * The canvas banner and the Launch page checklist both read this, so they never disagree.
 * With `atLaunch: false` (the canvas) only a missing Docker comes back; everything about
 * VirtualBox, VMware and Vagrant waits for Launch.
 */
export function providerProblem(
  data: BuildPreflight,
  provider: string,
  opts: { atLaunch?: boolean } = {},
): ProviderProblem | null {
  const atLaunch = opts.atLaunch ?? true;
  if (provider === "docker") {
    let message: string | null = null;
    if (!data.docker_available) {
      message = "Docker not detected on the API host. Build will fail. Install Docker Desktop or Docker Engine and click Re-check.";
    } else if (!data.docker_daemon) {
      message = `The Docker daemon is not running${data.detail ? ` (${data.detail})` : ""}. Start Docker and click Re-check.`;
    } else if (!data.compose_version) {
      message = "The 'docker compose' v2 plugin is missing. Install it and click Re-check.";
    } else if (!data.compose_supported) {
      message = `Docker Compose ${data.compose_version} is too old. 2.24 or newer is required.`;
    }
    return message ? { tone: "destructive", message } : null;
  }
  // VirtualBox/VMware/Vagrant missing, advice and FYIs all belong to the moment someone is about
  // to build, not to the canvas they are editing.
  if (!atLaunch) return null;
  if (data.provider_problem) return { tone: "destructive", message: data.provider_problem.message };
  const advice = data.provider_warnings?.[0];
  if (advice) return { tone: "warning", message: advice };
  if (!data.vagrant_available) {
    return { tone: "destructive", message: "Vagrant not detected on the API host. Build will fail. Install Vagrant 2.4+ and click Re-check." };
  }
  if (data.default_provider && data.default_provider !== provider) {
    return {
      tone: "warning",
      message: `System default provider is "${data.default_provider}", but this topology targets "${provider}". Build will force --provider ${provider}; this is just an FYI.`,
    };
  }
  return null;
}
