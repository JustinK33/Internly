// Lists the questions of an application form, in order, and marks each control so the filler can
// find it again. Returns [{key, kind, label, required, options: [{text, key}], value, section, hint}].
(root) => {
  const form = root ? document.querySelector(root) : document;
  if (!form) return [];
  const tidy = (s) => (s || "").replace(/\s+/g, " ").trim();
  const textOf = (e) => {
    if (!e) return "";
    const copy = e.cloneNode(true);
    copy.querySelectorAll("input,select,textarea,button,script,style,svg,ul").forEach((x) => x.remove());
    return tidy(copy.textContent);
  };
  // "Select One" or "-- No answer --" is a list waiting to be answered, not an answer.
  const placeholder = (s) => {
    const words = tidy(s).toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
    return (
      !words ||
      /^(select|please (select|choose))\b|^choose( (one|an?)( \w+)?| option)?$|^no answer$/.test(words)
    );
  };
  const answer = (s) => (placeholder(s) ? "" : tidy(s));
  // A field only a bot would fill in.
  const honeypot = (e) => {
    const names = `${e.name} ${e.id} ${e.className} ${e.getAttribute("data-automation-id")}`;
    if (/honey[-_ ]?pot|beecatcher|(^|[-_ \[])robots($|[-_ \]])/i.test(names)) return true;
    const said = title(e);
    const trap = /\b(leave .{0,20}(blank|empty)|do not (fill|enter))\b/i.test(said);
    if (/\brobots only\b/i.test(said) || (trap && /\b(robots?|humans?)\b/i.test(said))) return true;
    // Hidden file, radio and checkbox inputs are real, drawn over by the site.
    if (!e.matches("textarea, input:not([type=file]):not([type=radio]):not([type=checkbox])"))
      return false;
    if (e.tabIndex === -1 && e.closest("[aria-hidden=true]")) return true;
    // Where it sits on the page with everything around it scrolled back to the start.
    const box = e.getBoundingClientRect();
    let x = scrollX;
    let y = scrollY;
    for (let a = e.parentElement; a && a !== document.scrollingElement; a = a.parentElement) {
      x += a.scrollLeft;
      y += a.scrollTop;
    }
    return box.width > 0 && (box.right + x <= 0 || box.bottom + y <= 0);
  };
  // The legends and the heading a field sits under, one to a line. An h1 names the job.
  const section = (e) => {
    const parts = [];
    for (let set = e.closest("fieldset"); set; set = set.parentElement.closest("fieldset"))
      parts.push(textOf(set.querySelector(":scope > legend")));
    const headings = [
      ...(e.closest("form") || document).querySelectorAll(
        "h2,h3,h4,h5,h6,[role=heading]:not(h1):not([aria-level='1'])"
      ),
    ].filter((h) => h.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING);
    parts.push(textOf(headings.pop()));
    return parts.filter(Boolean).join("\n");
  };
  // The names a signature block goes by when it has no heading.
  const identifiers = (e) => {
    const parts = [e.name, e.id];
    // The form and the body are named for the site, not for a block of it.
    for (let a = e.parentElement; a && !a.matches("form, body, html"); a = a.parentElement)
      parts.push(a.getAttribute("class"));
    return tidy(parts.join(" "));
  };
  const shown = (e) => {
    const box = e.getBoundingClientRect();
    return box.width > 0 && box.height > 0 && getComputedStyle(e).visibility !== "hidden";
  };
  // One question's box, on each of the sites.
  const BOX =
    ".application-question, [class*=fieldEntry], .select__container, .text-input-wrapper," +
    " .input-wrapper, .file-upload, .form-group, fieldset";
  const TITLE =
    ".application-label, [class*=question-title], .upload-label, legend, label.label," +
    " label.control-label";
  const GROUP = "[role=radiogroup], [role=group]";
  const choice = (e) => e.type === "radio" || e.type === "checkbox";
  const byId = (id) => (id ? document.getElementById(id) : null);
  const labelledBy = (e) => byId((e.getAttribute("aria-labelledby") || "").split(" ")[0]);
  // A fieldset may be one question, or a whole part of the form with its own questions.
  const whole = (box) =>
    box.matches("fieldset") &&
    new Set(
      [...box.querySelectorAll("input:not([type=hidden]), select, textarea")].map(
        (x) => x.name || x.id
      )
    ).size > 1;
  // The words around a set of radios that have no other title.
  const around = (e) => {
    for (let a = e.parentElement; a && !a.matches("form, body"); a = a.parentElement) {
      if (a.querySelectorAll(`input[name="${CSS.escape(e.name)}"]`).length < 2) continue;
      const copy = a.cloneNode(true);
      copy
        .querySelectorAll("label, input, select, textarea, button, script, style, svg, ul")
        .forEach((x) => x.remove());
      if (tidy(copy.textContent)) return tidy(copy.textContent);
    }
    return "";
  };
  const title = (e) => {
    const box = e.closest(BOX);
    const own = e.id && document.querySelector(`label[for="${CSS.escape(e.id)}"]`);
    const labelled = labelledBy(e);
    let heading = box && box.querySelector(TITLE);
    // One title over several boxes, such as an address: each is named by what it shows.
    const several = () => box.querySelectorAll("input:not([type=hidden]), select, textarea").length > 1;
    if (heading && heading.htmlFor && heading.htmlFor !== e.id && e.placeholder && several())
      return tidy(e.placeholder);
    if (heading && box.matches("fieldset") && !choice(e) && (whole(box) || labelled))
      heading = null;
    if (choice(e)) {
      // JazzHR puts only "Please check one of the boxes below" above its disability choices.
      if (e.type === "radio" && /eeoc?[-_]disability/i.test(e.name)) return "Disability status";
      const set = e.closest(GROUP);
      const named = (set && labelledBy(set)) || byId(`${e.name}_label`);
      if (named) return textOf(named);
      if (box && whole(box)) heading = null;
      if (!heading && e.type === "radio" && around(e)) return around(e);
    }
    return (
      textOf(heading) ||
      textOf(labelled) ||
      textOf(own) ||
      textOf(e.labels && e.labels[0]) ||
      tidy(e.getAttribute("aria-label")) ||
      textOf(box && box.querySelector(TITLE))
    );
  };
  // A drawn radio or checkbox may say it is checked only on the element around the real one.
  const checked = (e) =>
    e.checked || e.closest("[role=radio], [role=checkbox]")?.getAttribute("aria-checked") === "true";
  const optionText = (e) =>
    textOf(e.labels && e.labels[0]) || tidy(e.value !== "on" ? e.value : "");
  const required = (e, label) => {
    let box = (choice(e) && e.closest(GROUP)) || e.closest(BOX);
    // What is required elsewhere in a whole part of the form says nothing about this field.
    if (box && whole(box)) box = null;
    const heading = box && box.matches(".form-group") && box.querySelector("label.control-label");
    return Boolean(
      e.required ||
        e.getAttribute("aria-required") === "true" ||
        /[*✱]\s*$/.test(label) ||
        /[*✱]\s*$/.test(textOf(heading)) ||
        e.closest(".gnewtonRequired") ||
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
      section: section(element),
      hint: identifiers(element),
      ...extra,
    });
  };

  // Workday draws a list as a button, a date as boxes and a search as a box that needs a pick.
  const LIST = "[data-automation-id^=formField] button[aria-haspopup=listbox]";
  const DATE = "[data-automation-id=dateInputWrapper]";
  const controls = `input, textarea, select, [class*=yesno], ${LIST}, ${DATE}`;
  for (const e of form.querySelectorAll(controls)) {
    if (seen.has(e)) continue;
    if (e.matches(LIST)) {
      // The text box beside it only holds what was picked.
      if (e.nextElementSibling?.matches("input")) seen.add(e.nextElementSibling);
      add(e, "listbox", { value: answer(e.textContent) });
      continue;
    }
    if (e.matches(DATE)) {
      const boxes = [...e.querySelectorAll("input")];
      boxes.forEach((x) => seen.add(x));
      const legend = e.closest("fieldset")?.querySelector("legend");
      const named = legend?.querySelector("label, [data-automation-id=richText]") || legend;
      if (boxes.length)
        add(boxes[0], "yours", { label: textOf(named), value: boxes.map((x) => x.value).join("") });
      continue;
    }
    if (e.matches("[data-uxi-widget-type=selectinput]")) {
      const picked = e.closest("[data-automation-id=multiSelectContainer]");
      const pills = [...(picked?.querySelectorAll("[data-automation-id=selectedItem]") || [])];
      add(e, "yours", { value: pills.map((x) => tidy(x.textContent)).join("; ") });
      continue;
    }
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
    // Captchas, a bot trap and a box that asks to be sent text messages.
    if (/captcha|^fax_number|textmessagingoptin/i.test(e.name || e.id)) continue;
    // A drawn radio or checkbox may hide the real one, which is still the question.
    const drawn = choice(e) && e.closest("[role=radio], [role=checkbox]");
    if (e.getAttribute("aria-hidden") === "true" && !e.matches("select") && !drawn) continue;
    if (e.disabled || honeypot(e)) continue;
    if (type === "file") {
      // Ashby's "fill from resume" box is not the resume question.
      if (e.closest("[class*=autofill]")) continue;
      // Workday names its uploader only by the heading of the group around it.
      const group = e.matches("[data-automation-id=file-upload-input-ref]")
        && e.closest("[role=group][aria-labelledby]");
      const named = title(e) || (group ? textOf(labelledBy(group)) : "");
      const hint = `${e.id} ${e.name} ${named}`;
      add(e, "file", { label: named || e.name || e.id, hint, value: e.files.length ? "set" : "" });
      continue;
    }
    if (type === "radio" || type === "checkbox") {
      let box = e.closest(GROUP) || e.closest("fieldset, .application-question, [class*=fieldEntry]");
      if (box && whole(box)) box = null;
      const group = [...(box || document).querySelectorAll(`input[type=${type}]`)].filter(
        (x) => (type === "checkbox" && box) || x.name === e.name
      );
      group.forEach((x) => seen.add(x));
      const lone = type === "checkbox" && group.length === 1;
      add(e, lone ? "checkbox" : type === "radio" ? "radio" : "checkboxes", {
        label: lone ? tidy(`${title(e)} ${optionText(e)}`) : title(e),
        options: group.map((x) => ({ text: optionText(x), key: mark(x) })),
        value: group.filter(checked).map(optionText).map(answer).filter(Boolean).join("; "),
      });
      continue;
    }
    if (e.getAttribute("role") === "combobox") {
      const single = e.closest(".select-shell")?.querySelector("[class*=single-value]");
      add(e, "combobox", { value: answer(single ? single.textContent : e.value) });
      continue;
    }
    if (e.matches("select")) {
      const chosen = e.selectedOptions[0];
      add(e, "select", {
        options: [...e.options].map((o) => ({ text: tidy(o.textContent), key: "" })),
        value: chosen && chosen.value ? answer(chosen.textContent) : "",
      });
      continue;
    }
    if (!shown(e)) continue;
    add(e, e.matches("textarea") ? "textarea" : "text", { value: e.value });
  }
  document.body.dataset.internlyNext = String(next);
  return out;
}
