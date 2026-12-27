// The behaviour of the real widgets, as far as filling and submitting goes.
for (const shell of document.querySelectorAll(".select-shell")) {
  const input = shell.querySelector("[role=combobox]");
  const shown = shell.querySelector(".select__value");
  const all = shell.dataset.options.split("|");
  let menu;
  const close = () => { menu?.remove(); menu = null; };
  const open = () => {
    close();
    menu = document.createElement("div");
    menu.className = "select__menu";
    for (const text of all.filter((o) => o.toLowerCase().includes(input.value.toLowerCase()))) {
      const option = document.createElement("div");
      option.setAttribute("role", "option");
      option.textContent = text;
      option.onmousedown = (e) => e.preventDefault();
      option.onclick = () => {
        shown.textContent = text;
        shown.className = "select__value select__single-value";
        input.value = "";
        close();
      };
      menu.append(option);
    }
    shell.append(menu);
  };
  input.addEventListener("click", open);
  input.addEventListener("input", open);
  input.addEventListener("blur", close);
}
for (const group of document.querySelectorAll("div[class*=yesno]")) {
  const buttons = group.querySelectorAll("button");
  for (const button of buttons) {
    button.onclick = () => buttons.forEach((b) => b.setAttribute("aria-pressed", b === button));
  }
}
const form = document.getElementById("application");
const send = async () => {
  await fetch("/submit", { method: "POST", body: "sent" });
  form.remove();
  document.body.append("Thank you for applying. Your application has been submitted.");
};
form.addEventListener("submit", (e) => { e.preventDefault(); send(); });
const lever = document.getElementById("btn-submit");
if (lever) lever.onclick = send;
