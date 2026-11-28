const demoTabs = document.querySelector('[data-demo-tabs]');
const tabs = Array.from(demoTabs.querySelectorAll('button'));
const panels = tabs.map(tab => document.getElementById(tab.dataset.panel));
const tabByHash = () => panels.findIndex(panel => `#${panel.id}` === location.hash);

function showPanel(activeIndex) {
  tabs.forEach((tab, index) => {
    const active = index === activeIndex;
    tab.setAttribute('aria-selected', String(active));
    tab.tabIndex = active ? 0 : -1;
    panels[index].hidden = !active;
  });
}

demoTabs.setAttribute('role', 'tablist');
tabs.forEach((tab, index) => {
  const panel = panels[index];
  tab.setAttribute('role', 'tab');
  tab.setAttribute('aria-controls', panel.id);
  tab.addEventListener('click', () => showPanel(index));
  panel.setAttribute('role', 'tabpanel');
  panel.setAttribute('aria-labelledby', tab.id);
  panel.tabIndex = 0;
});

demoTabs.addEventListener('keydown', event => {
  const current = tabs.indexOf(event.target);
  if (current === -1) return;

  const destinations = {
    ArrowLeft: (current - 1 + tabs.length) % tabs.length,
    ArrowRight: (current + 1) % tabs.length,
    Home: 0,
    End: tabs.length - 1,
  };
  const next = destinations[event.key];
  if (typeof next !== 'number') return;

  event.preventDefault();
  showPanel(next);
  tabs[next].focus();
});

showPanel(Math.max(0, tabByHash()));
demoTabs.hidden = false;

window.addEventListener('hashchange', () => {
  const index = tabByHash();
  if (index === -1) return;

  showPanel(index);
  panels[index].scrollIntoView();
});
