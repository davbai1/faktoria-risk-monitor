/* Keep review state on the server. JavaScript enhances charts and form feedback. */
"use strict";

if (document.querySelector("[data-source-polling]")) {
    const refresh = () => {
        if (!document.hidden && document.activeElement === document.body) {
            window.location.reload();
        } else {
            window.setTimeout(refresh, 4500);
        }
    };
    window.setTimeout(refresh, 4500);
}

const submitting = document.querySelectorAll("button[data-busy]");
for (const button of submitting) {
    const original = button.textContent;
    button.form.addEventListener("submit", () => {
        button.disabled = true;
        button.textContent = button.dataset.busy;
    });
    window.addEventListener("pageshow", () => {
        button.disabled = false;
        button.textContent = original;
    });
}

const canvas = document.getElementById("activity-chart");
if (canvas) {
    const series = JSON.parse(canvas.dataset.series);
    const context = canvas.getContext("2d");
    let active = null;
    const style = getComputedStyle(canvas);
    const formatDay = new Intl.DateTimeFormat("en", {month: "short", day: "numeric", timeZone: "UTC"});
    const dateLabel = value => formatDay.format(new Date(value + "T00:00:00Z"));

    function bounds() {
        return {width: canvas.clientWidth, height: canvas.clientHeight, left: 36, top: 16, right: 12, bottom: 30};
    }

    function draw() {
        if (!context) return;
        const {width, height, left, top, right, bottom} = bounds();
        if (width < 80 || height < 80) return;
        const scale = window.devicePixelRatio || 1;
        canvas.width = width * scale;
        canvas.height = height * scale;
        context.scale(scale, scale);
        const plotWidth = width - left - right;
        const plotHeight = height - top - bottom;
        const maximum = Math.max(2, ...series.map(point => Math.max(point.opened, point.reviewed)));
        const step = Math.max(1, Math.ceil(maximum / 4));
        const topValue = step * 4;
        const x = index => left + index * plotWidth / (series.length - 1);
        const y = number => top + (1 - number / topValue) * plotHeight;
        const ink = style.getPropertyValue("--muted").trim();
        context.font = "11px system-ui";
        for (let value = 0; value <= topValue; value += step) {
            context.strokeStyle = style.getPropertyValue("--line");
            context.beginPath();
            context.moveTo(left, y(value));
            context.lineTo(width - right, y(value));
            context.stroke();
            context.fillStyle = ink;
            context.textAlign = "right";
            context.fillText(String(value), left - 7, y(value) + 4);
        }
        const labelCount = width < 440 ? 3 : 5;
        for (let i = 0; i < labelCount; i++) {
            const index = Math.round(i * (series.length - 1) / (labelCount - 1));
            context.textAlign = i === 0 ? "left" : i === labelCount - 1 ? "right" : "center";
            context.fillText(dateLabel(series[index].date), x(index), height - 8);
        }
        for (const [field, token] of [["opened", "--blue"], ["reviewed", "--teal"]]) {
            const color = style.getPropertyValue(token).trim();
            context.strokeStyle = color;
            context.lineWidth = 2;
            context.beginPath();
            series.forEach((point, index) => {
                if (index === 0) context.moveTo(x(index), y(point[field]));
                else context.lineTo(x(index), y(point[field]));
            });
            context.stroke();
            if (active !== null) {
                context.fillStyle = color;
                context.beginPath();
                context.arc(x(active), y(series[active][field]), 4, 0, 2 * Math.PI);
                context.fill();
            }
        }
        if (active !== null) {
            const marker = series[active];
            const text = dateLabel(marker.date) + "   Observations " + marker.opened + "   Reviewed " + marker.reviewed;
            context.font = "12px system-ui";
            const textWidth = context.measureText(text).width;
            const tooltipX = Math.min(Math.max(4, x(active) - textWidth / 2), width - textWidth - 17);
            context.fillStyle = style.getPropertyValue("--canvas");
            context.fillRect(tooltipX, 2, textWidth + 13, 23);
            context.fillStyle = style.getPropertyValue("--ink");
            context.textAlign = "left";
            context.fillText(text, tooltipX + 6, 17);
        }
    }

    canvas.addEventListener("pointermove", event => {
        const {left, right, width} = bounds();
        const fraction = (event.clientX - canvas.getBoundingClientRect().left - left) / (width - left - right);
        const next = Math.min(series.length - 1, Math.max(0, Math.round(fraction * (series.length - 1))));
        if (next !== active) {
            active = next;
            draw();
        }
    });
    canvas.addEventListener("pointerleave", () => {
        active = null;
        draw();
    });
    new ResizeObserver(draw).observe(canvas);
    draw();
}

// Let nearby cards move slightly toward a mouse or trackpad pointer.
const pointerMotion = matchMedia("(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)");
for (const region of document.querySelectorAll(".metrics, .monitoring")) {
    const cards = [...region.querySelectorAll(".metric, .panel")];
    let frame = 0;
    let pointer = null;

    function resetCards() {
        cancelAnimationFrame(frame);
        frame = 0;
        pointer = null;
        for (const card of cards) card.style.removeProperty("translate");
    }

    region.addEventListener("pointermove", event => {
        if (!pointerMotion.matches || event.pointerType !== "mouse") return;
        pointer = {x: event.clientX, y: event.clientY};
        if (frame) return;
        frame = requestAnimationFrame(() => {
            frame = 0;
            if (!pointer) return;
            for (const card of cards) {
                const rect = card.getBoundingClientRect();
                const gapX = Math.max(rect.left - pointer.x, 0, pointer.x - rect.right);
                const gapY = Math.max(rect.top - pointer.y, 0, pointer.y - rect.bottom);
                const proximity = Math.max(0, 1 - Math.hypot(gapX, gapY) / 42);
                if (!proximity || card.matches(":focus-within")) {
                    card.style.removeProperty("translate");
                    continue;
                }
                const dx = (pointer.x - rect.left - rect.width / 2) / Math.max(1, rect.width / 2);
                const dy = (pointer.y - rect.top - rect.height / 2) / Math.max(1, rect.height / 2);
                const x = Math.max(-1, Math.min(1, dx)) * proximity * 3;
                const y = Math.max(-1, Math.min(1, dy)) * proximity * 2 - proximity;
                card.style.translate = `${x.toFixed(2)}px ${y.toFixed(2)}px`;
            }
        });
    });
    region.addEventListener("pointerleave", resetCards);
    region.addEventListener("pointercancel", resetCards);
    region.addEventListener("focusin", resetCards);
    pointerMotion.addEventListener("change", resetCards);
}
