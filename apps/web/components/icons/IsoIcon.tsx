import * as React from "react";

import { cn } from "@/lib/utils/cn";
import type { IsoSymbol, OsChip } from "@/lib/icons/iso";

interface IsoIconProps extends Omit<React.SVGProps<SVGSVGElement>, "name"> {
  name: IsoSymbol;
  size?: number;
}

/** One isometric node icon from the inline sprite (see IsoSprite). */
export function IsoIcon({ name, size, className, ...rest }: IsoIconProps): React.ReactElement {
  return (
    <svg
      viewBox="0 0 64 64"
      width={size}
      height={size}
      className={cn("select-none", className)}
      aria-hidden="true"
      focusable="false"
      {...rest}
    >
      <use href={`#x-${name}`} />
    </svg>
  );
}

/** OS or vendor chip glyph (`os-*` symbols). */
export function OsChipIcon({ name, size = 14, className }: { name: OsChip; size?: number; className?: string }): React.ReactElement {
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className} aria-hidden="true" focusable="false">
      <use href={`#os-${name}`} />
    </svg>
  );
}
