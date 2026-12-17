// Standalone sidebar control. Loaded BEFORE app.js so navigation works even if the app JS fails.
'use strict';
const sidebarShell = document.querySelector('.app-shell');
const mobileSidebar = () => window.matchMedia('(max-width:900px)').matches;
let desktopSidebarCollapsed = false;
try { desktopSidebarCollapsed = localStorage.getItem('glassbox-sidebar-collapsed') === 'true'; } catch (_) {}
function syncSidebar() {
  if (!sidebarShell) return;
  if (mobileSidebar()) {
    sidebarShell.classList.remove('sidebar-collapsed');
  } else {
    sidebarShell.classList.remove('mobile-nav-open');
    sidebarShell.classList.toggle('sidebar-collapsed', desktopSidebarCollapsed);
  }
  const open = mobileSidebar() ? sidebarShell.classList.contains('mobile-nav-open') : !desktopSidebarCollapsed;
  const toggle = document.getElementById('sidebar-toggle');
  if (toggle) {
    toggle.setAttribute('aria-expanded', String(open));
    toggle.setAttribute('aria-label', open ? 'Hide sidebar' : 'Show sidebar');
    toggle.title = open ? 'Hide sidebar' : 'Show sidebar';
    const label = toggle.querySelector('span');
    if (label) label.textContent = open ? 'HIDE SIDEBAR' : 'SHOW SIDEBAR';
  }
  const backdrop = document.getElementById('sidebar-backdrop');
  if (backdrop) backdrop.setAttribute('aria-hidden', String(!open));
}
function collapseSidebar() {
  if (!sidebarShell) return;
  if (mobileSidebar()) sidebarShell.classList.remove('mobile-nav-open');
  else {
    desktopSidebarCollapsed = true;
    try { localStorage.setItem('glassbox-sidebar-collapsed', 'true'); } catch (_) {}
  }
  syncSidebar();
}
function toggleSidebar() {
  if (!sidebarShell) return;
  if (mobileSidebar()) sidebarShell.classList.toggle('mobile-nav-open');
  else {
    desktopSidebarCollapsed = !desktopSidebarCollapsed;
    try { localStorage.setItem('glassbox-sidebar-collapsed', String(desktopSidebarCollapsed)); } catch (_) {}
  }
  syncSidebar();
}
const sidebarToggle = document.getElementById('sidebar-toggle');
const sidebarClose = document.getElementById('sidebar-close');
const sidebarBackdrop = document.getElementById('sidebar-backdrop');
if (sidebarToggle) sidebarToggle.addEventListener('click', toggleSidebar);
if (sidebarClose) sidebarClose.addEventListener('click', collapseSidebar);
if (sidebarBackdrop) sidebarBackdrop.addEventListener('click', collapseSidebar);
document.addEventListener('keydown', function(e) {
  if (e.key === 'Escape' && sidebarShell && sidebarShell.classList.contains('mobile-nav-open')) {
    collapseSidebar();
    if (sidebarToggle) sidebarToggle.focus();
  }
});
window.addEventListener('resize', syncSidebar);
syncSidebar();
