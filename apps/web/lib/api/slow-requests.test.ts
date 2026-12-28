import { expect, it } from "vitest";
import config from "../../next.config";

// Next.js gives up on the API after 30 seconds by default. Stopping a lab of eight virtual
// machines may take almost 28 minutes, and the window has to hear how it ended.
it("waits for the API as long as the largest lab can take", () => {
  expect(config.experimental?.proxyTimeout).toBeGreaterThanOrEqual(30 * 60 * 1000);
});
