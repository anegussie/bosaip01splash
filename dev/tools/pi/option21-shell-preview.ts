import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { mkdtemp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

const option21Models = new Set([
  "ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF:Q2_0",
  "qwen3.8-flash-next-q2-0-dflash2-bf16-splash",
]);
const previewBytes = 3 * 1024;

export default function option21ShellPreview(pi: ExtensionAPI) {
  if (process.env.SPLASH_PI_SHELL_PREVIEW !== "1") return;

  pi.on("tool_result", async (event, ctx) => {
    if (
      event.toolName !== "bash" || event.parentToolCallId || event.isError ||
      ctx.model?.provider !== "splash-local" || !option21Models.has(ctx.model.id) ||
      event.content.length !== 1
    ) return;
    const [result] = event.content;
    if (result.type !== "text") return;
    const bytes = Buffer.from(result.text);
    if (bytes.length <= previewBytes || event.details?.fullOutputError) return;

    let fullOutputPath = event.details?.fullOutputPath;
    if (!fullOutputPath) {
      if (event.details?.truncation?.truncated) return;
      try {
        const directory = await mkdtemp(join(tmpdir(), "pi-option21-shell-"));
        fullOutputPath = join(directory, "result.txt");
        await writeFile(fullOutputPath, bytes, { mode: 0o600 });
      } catch {
        return;
      }
    }

    let start = bytes.length - previewBytes;
    const newline = bytes.indexOf(0x0a, start);
    if (newline >= 0 && newline + 1 < bytes.length) start = newline + 1;
    while ((bytes[start] & 0xc0) === 0x80) start++;
    const text = `[Shell output preview. Full output saved at ${fullOutputPath}.]\n${bytes.subarray(start).toString()}`;
    const structured = event.structuredContent;
    return {
      content: [{ type: "text", text }],
      details: { ...event.details, fullOutputPath },
      structuredContent: structured && typeof structured === "object" && !Array.isArray(structured)
        ? { ...structured, output: text, truncated: true, full_output_path: fullOutputPath }
        : undefined,
    };
  });
}
