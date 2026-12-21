import * as React from "react";

import { SettingsNav } from "@/components/settings/SettingsNav";

export default function SettingsHubLayout({ children }: { children: React.ReactNode }): React.ReactElement {
  return (
    <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:gap-7">
      <SettingsNav />
      <div className="flex min-w-0 flex-1 flex-col gap-4">{children}</div>
    </div>
  );
}
