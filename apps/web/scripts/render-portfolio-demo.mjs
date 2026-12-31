import { spawnSync } from "node:child_process";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

function run(command, args, capture = false) {
  const result = spawnSync(command, args, {
    stdio: capture ? ["ignore", "pipe", "inherit"] : "inherit",
    encoding: "utf8",
  });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`${command} failed with exit ${result.status}`);
  return result.stdout;
}

export async function renderDemo(work, artifacts, scenes) {
  const recordings = new Map();
  for (const scene of scenes) {
    if (recordings.has(scene.label)) continue;
    const file = path.join(work, `${scene.label}.webm`);
    const length = Number(
      run(
        "ffprobe",
        ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", file],
        true
      )
    );
    const lastEnd = Math.max(
      ...scenes.filter((item) => item.label === scene.label).map((item) => item.end)
    );
    // Playwright's video begins on the first encoded frame. Align the markers with
    // the actual recorded end and leave a small margin before the next UI action.
    recordings.set(scene.label, { file, length, offset: length - lastEnd });
  }

  const segments = [];
  for (const [index, scene] of scenes.entries()) {
    const recording = recordings.get(scene.label);
    const start = Math.max(0, scene.start + recording.offset);
    const end = Math.min(recording.length, scene.end + recording.offset - 0.3);
    const captured = end - start;
    if (captured < 0.5) throw new Error(`Invalid clip for ${scene.title}`);

    const target = scene.seconds;
    const speed = Math.min(1, target / captured);
    const title = path.join(work, `title-${index}.txt`);
    const caption = path.join(work, `caption-${index}.txt`);
    const segment = path.join(work, `segment-${index}.mp4`);
    await writeFile(title, scene.title);
    await writeFile(caption, scene.caption);

    const filter = [
      `trim=duration=${captured}`,
      `setpts=${speed}*(PTS-STARTPTS)`,
      `tpad=stop_mode=clone:stop_duration=${target}`,
      `trim=duration=${target}`,
      "fps=25",
      "scale=1600:824",
      "pad=1600:900:0:0:color=0x14201c",
      `drawtext=font='Sans':textfile='${title}':fontcolor=0xf07853:fontsize=22:x=30:y=831`,
      `drawtext=font='Sans':textfile='${caption}':fontcolor=0xede8d8:fontsize=20:x=30:y=862`,
    ].join(",");
    run("ffmpeg", [
      "-hide_banner",
      "-loglevel",
      "error",
      "-y",
      "-ss",
      start.toFixed(3),
      "-i",
      recording.file,
      "-vf",
      filter,
      "-an",
      "-c:v",
      "libx264",
      "-preset",
      "fast",
      "-crf",
      "23",
      "-pix_fmt",
      "yuv420p",
      "-t",
      String(target),
      segment,
    ]);
    segments.push(segment);
  }

  const concat = path.join(work, "concat.txt");
  await writeFile(concat, segments.map((file) => `file '${file}'`).join("\n") + "\n");
  run("ffmpeg", [
    "-hide_banner",
    "-loglevel",
    "error",
    "-y",
    "-f",
    "concat",
    "-safe",
    "0",
    "-i",
    concat,
    "-c",
    "copy",
    "-movflags",
    "+faststart",
    path.join(artifacts, "repoatlas-demo.mp4"),
  ]);
  console.log("Saved docs/artifacts/repoatlas-demo.mp4");
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const work = process.env.DEMO_WORK_DIR;
  if (!work) throw new Error("Set DEMO_WORK_DIR to the completed recording directory.");
  const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
  const scenes = JSON.parse(await readFile(path.join(work, "scenes.json"), "utf8"));
  await renderDemo(work, path.join(root, "docs/artifacts"), scenes);
}
