// Lists the questions of an application form, in order, and marks each control so the filler can
// find it again. Returns [{key, kind, label, required, options: [{text, key}], value}].
() => {
  const tidy = (s) => (s || "").replace(/\s+/g, " ").trim();
  const textOf = (e) => {
    if (!e) return "";
    const copy = e.cloneNode(true);
    copy.querySelectorAll("input,select,textarea,button,script,style,ul").forEach((x) => x.remove());
    return tidy(copy.textContent);
  };
  const shown = (e) => {
    const box = e.getBoundingClientRect();
    return box.width > 0 && box.height > 0 && getComputedStyle(e).visibility !== "hidden";
  };
  // One question's box, on each of the three sites.
  const BOX =
    ".application-question, [class*=fieldEntry], .select__container, .text-input-wrapper," +
    " .input-wrapper, .file-upload, fieldset";
  const TITLE =
    ".application-label, [class*=question-title], .upload-label, legend, label.label";
  const title = (e) => {
    const box = e.closest(BOX);
    const own = e.id && document.querySelector(`label[for="${CSS.escape(e.id)}"]`);
    const heading = box && box.querySelector(TITLE);
    const labelled = document.getElementById((e.getAttribute("aria-labelledby") || "").split(" ")[0]);
    return (
      textOf(heading) ||
      textOf(own) ||
      textOf(e.labels && e.labels[0]) ||
      textOf(labelled) ||
      tidy(e.getAttribute("aria-label"))
    );
  };
  const optionText = (e) =>
    textOf(e.labels && e.labels[0]) || tidy(e.value !== "on" ? e.value : "");
  const required = (e, label) => {
    const box = e.closest(BOX);
    return Boolean(
      e.required ||
        e.getAttribute("aria-required") === "true" ||
        /[*✱]\s*$/.test(label) ||
        (box && box.querySelector("[class*=_required], .required, .required-field, [aria-required=true]")) ||
        (box && box.getAttribute("aria-required") === "true")
    );
  };
  let next = Number(document.body.dataset.internlyNext || 0);
  const mark = (e) => {
    if (!e.dataset.internly) e.dataset.internly = String(++next);
    return e.dataset.internly;
  };

  const out = [];
  const seen = new Set();
  const add = (element, kind, extra) => {
    const label = extra.label !== undefined ? extra.label : title(element);
    out.push({
      key: mark(element),
      kind,
      label,
      required: required(element, label),
      options: [],
      value: "",
      ...extra,
    });
  };

  for (const e of document.querySelectorAll("input, textarea, select, [class*=yesno]")) {
    if (seen.has(e)) continue;
    if (e.matches("div[class*=yesno]")) {
      const buttons = [...e.querySelectorAll("button[type=button]")];
      if (buttons.length < 2) continue;
      e.querySelectorAll("input").forEach((x) => seen.add(x));
      const pressed = buttons.find(
        (b) => b.getAttribute("aria-pressed") === "true" || /selected|active/i.test(b.className)
      );
      add(e, "yesno", {
        options: buttons.map((b) => ({ text: tidy(b.textContent), key: mark(b) })),
        value: pressed ? tidy(pressed.textContent) : "",
      });
      continue;
    }
    if (!e.matches("input, textarea, select")) continue;
    const type = e.type;
    if (["hidden", "submit", "button", "password", "search"].includes(type)) continue;
    if (/captcha/i.test(e.name + e.id)) continue;
    if (e.getAttribute("aria-hidden") === "true" && !e.matches("select")) continue;
    if (e.disabled) continue;
    if (type === "file") {
      // Ashby's "fill from resume" box is not the resume question.
      if (e.closest("[class*=autofill]")) continue;
      const hint = `${e.id} ${e.name} ${title(e)}`;
      add(e, "file", { label: title(e) || e.name || e.id, hint, value: e.files.length ? "set" : "" });
      continue;
    }
    if (type === "radio" || type === "checkbox") {
      const box = e.closest("fieldset, .application-question, [class*=fieldEntry]");
      const group = [...(box || document).querySelectorAll(`input[type=${type}]`)].filter(
        (x) => (type === "checkbox" && box) || x.name === e.name
      );
      group.forEach((x) => seen.add(x));
      const lone = type === "checkbox" && group.length === 1;
      add(e, lone ? "checkbox" : type === "radio" ? "radio" : "checkboxes", {
        label: lone ? tidy(`${title(e)} ${optionText(e)}`) : title(e),
        options: group.map((x) => ({ text: optionText(x), key: mark(x) })),
        value: group.filter((x) => x.checked).map(optionText).join("; "),
      });
      continue;
    }
    if (e.getAttribute("role") === "combobox") {
      const single = e.closest(".select-shell")?.querySelector("[class*=single-value]");
      add(e, "combobox", { value: single ? tidy(single.textContent) : tidy(e.value) });
      continue;
    }
    if (e.matches("select")) {
      const chosen = e.selectedOptions[0];
      add(e, "select", {
        options: [...e.options].map((o) => ({ text: tidy(o.textContent), key: "" })),
        value: chosen && chosen.value ? tidy(chosen.textContent) : "",
      });
      continue;
    }
    if (!shown(e)) continue;
    add(e, e.matches("textarea") ? "textarea" : "text", { value: e.value });
  }
  document.body.dataset.internlyNext = String(next);
  return out;
}
