import { ISO_SPRITE_MARKUP } from "./iso-sprite-markup";

/**
 * Inline isometric icon sprite. Mount once in the root layout.
 *
 * It is zero size and absolutely positioned rather than `display: none`,
 * because gradients referenced from `<use>` stop rendering when their
 * `<defs>` are hidden. The markup is static and generated from iso.py.
 */
export function IsoSprite(): React.ReactElement {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      xmlns="http://www.w3.org/2000/svg"
      style={{ position: "absolute", width: 0, height: 0, overflow: "hidden" }}
      dangerouslySetInnerHTML={{ __html: ISO_SPRITE_MARKUP }}
    />
  );
}
