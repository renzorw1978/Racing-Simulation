"""Accessible page tabs with server-side selection and profile-back support."""
import streamlit as st

from ui import route


PAGE_TABS_JS = """
export default function(component) {
    const {parentElement, data, setTriggerValue} = component;
    const list = parentElement.querySelector('[role="tablist"]');
    list.replaceChildren();
    data.labels.forEach((label) => {
        const tab = document.createElement('button');
        tab.type = 'button';
        tab.setAttribute('role', 'tab');
        tab.setAttribute('aria-selected', String(label === data.selected));
        tab.tabIndex = label === data.selected ? 0 : -1;
        tab.textContent = label;
        tab.onclick = () => setTriggerValue('selected', label);
        tab.onkeydown = (event) => {
            const buttons = Array.from(list.children);
            const index = buttons.indexOf(tab);
            let next;
            if (event.key === 'ArrowRight') next = (index + 1) % buttons.length;
            if (event.key === 'ArrowLeft') next = (index - 1 + buttons.length) % buttons.length;
            if (event.key === 'Home') next = 0;
            if (event.key === 'End') next = buttons.length - 1;
            if (next !== undefined) { event.preventDefault(); buttons[next].focus(); }
        };
        list.appendChild(tab);
    });
}
"""

_page_tabs = st.components.v2.component(
    "racing_page_tabs",
    html='<div role="tablist" aria-label="Page views"></div>',
    css="""
    [role=tablist] {display:flex;gap:1.5rem;overflow-x:auto;border-bottom:1px solid var(--st-border-color,#dce2e9);}
    button {font:inherit;white-space:nowrap;background:transparent;border:0;border-bottom:3px solid transparent;
            padding:.7rem 0;color:var(--st-text-color,#18283f);cursor:pointer;}
    button[aria-selected=true] {color:var(--st-primary-color,#2469d8);border-bottom-color:var(--st-primary-color,#2469d8);font-weight:600;}
    button:focus-visible {outline:2px solid var(--st-primary-color,#2469d8);outline-offset:-2px;}
    """,
    js=PAGE_TABS_JS,
)


def page_tabs(labels, key):
    current = route()
    selected = current.get("view")
    if selected not in labels:
        selected = labels[0]
        current["view"] = selected
    result = _page_tabs(data={"labels": labels, "selected": selected}, key=key,
                        on_selected_change=lambda: None)
    if result.selected in labels and result.selected != selected:
        current["view"] = result.selected
        current["entity"] = None
        st.rerun()
    return selected
