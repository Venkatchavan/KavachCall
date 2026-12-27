// The caller supplies a stock warning and optional translated description, never case data.
export default function ({ parentElement, data }) {
  const button = parentElement.querySelector("button");
  button.textContent = data.save;
  button.onclick = async () => {
    await document.fonts.ready;
    const canvas = document.createElement("canvas");
    canvas.width = 1080;
    canvas.height = 1080;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#202950";
    ctx.fillRect(0, 0, 1080, 1080);
    ctx.fillStyle = "#ffc09c";
    ctx.font = 'bold 46px "DM Sans", sans-serif';
    ctx.fillText("Kavach AI", 80, 117);
    ctx.textAlign = "right";
    ctx.font = "36px sans-serif";
    ctx.fillText(data.family, 1000, 117, 630);
    ctx.textAlign = "left";
    ctx.fillRect(80, 177, 920, 3);
    ctx.fillStyle = "#fff";
    ctx.font = "bold 78px sans-serif";
    ctx.fillText(data.title, 80, 316, 920);
    let lines;
    let size = 58;
    let lineHeight;
    do {
      size -= 2;
      ctx.font = size + "px sans-serif";
      lineHeight = Math.ceil(size * 1.48);
      lines = [""];
      for (const word of data.tip.split(/\s+/)) {
        const last = lines.length - 1;
        const next = (lines[last] + " " + word).trim();
        if (lines[last] && ctx.measureText(next).width > 910) lines.push(word);
        else lines[last] = next;
      }
    } while (lines.length * lineHeight > 470 && size > 22);
    // Reserve a separate footer even on devices with wider fallback fonts.
    lineHeight = Math.min(lineHeight, 470 / lines.length);
    lines.forEach((line, i) => ctx.fillText(line, 80, 383 + (i + .75) * lineHeight, 920));
    ctx.fillStyle = "#ffc09c";
    ctx.fillRect(80, 876, 920, 3);
    ctx.font = "bold 48px sans-serif";
    ctx.fillText(data.report + "  1930", 80, 986, 528);
    ctx.textAlign = "right";
    ctx.font = "36px sans-serif";
    ctx.fillText("cybercrime.gov.in", 1000, 986, 365);
    const link = document.createElement("a");
    link.download = "kavach-warning.png";
    link.href = canvas.toDataURL("image/png");
    link.click();
  };
}
