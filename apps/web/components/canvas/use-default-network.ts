"use client";

import { BUILTIN_NETWORK, getWorkspaceDefaults } from "@/lib/settings/defaults";

/** True while the lab network is still the workspace default network. */
export function useWorkspaceDefaultsSource(cidr: string): { isDefault: boolean } {
  const net = getWorkspaceDefaults()?.network_defaults ?? BUILTIN_NETWORK;
  return { isDefault: net.cidr === cidr };
}
