/**
 * main.js — FlaskBlog client-side interactions.
 *
 * Concepts:
 *  - Dropdown menus with click-outside-to-close
 *  - Mobile nav toggle
 *  - Auto-dismiss flash messages
 *  - Scroll-based navbar shadow
 *  - Inject current year in footer (used by context processor but JS backup)
 */

document.addEventListener('DOMContentLoaded', () => {

  // ── DROPDOWN MENUS ──────────────────────────────────────────────────
  // All elements with class .nav-dropdown get click-toggle behaviour.
  // Clicking outside any open dropdown closes it.
  const dropdowns = document.querySelectorAll('.nav-dropdown');

  dropdowns.forEach(dropdown => {
    const trigger = dropdown.querySelector('.nav-dropdown-trigger');
    if (!trigger) return;

    trigger.addEventListener('click', (e) => {
      e.stopPropagation();
      const isOpen = dropdown.classList.contains('open');

      // Close all other dropdowns first
      dropdowns.forEach(d => d.classList.remove('open'));

      // Toggle this one
      if (!isOpen) dropdown.classList.add('open');
    });
  });

  // Click outside closes all dropdowns
  document.addEventListener('click', () => {
    dropdowns.forEach(d => d.classList.remove('open'));
  });

  // ── MOBILE NAV TOGGLE ───────────────────────────────────────────────
  const mobileBtn = document.getElementById('mobileMenuBtn');
  const navLinks = document.querySelector('.nav-links');
  const navActions = document.querySelector('.nav-actions');

  mobileBtn?.addEventListener('click', () => {
    const isOpen = mobileBtn.classList.toggle('open');
    if (navLinks) {
      navLinks.style.display = isOpen ? 'flex' : '';
      navLinks.style.flexDirection = 'column';
      navLinks.style.position = isOpen ? 'absolute' : '';
      navLinks.style.top = isOpen ? '64px' : '';
      navLinks.style.left = '0';
      navLinks.style.right = '0';
      navLinks.style.background = '#fff';
      navLinks.style.padding = '1rem';
      navLinks.style.borderBottom = '1px solid var(--color-border)';
      navLinks.style.zIndex = '99';
    }
  });

  // ── AUTO-DISMISS FLASH MESSAGES ─────────────────────────────────────
  // Flash messages auto-remove after 5 seconds (success) or 8 seconds (others)
  document.querySelectorAll('.flash').forEach(flash => {
    const isSuccess = flash.classList.contains('flash-success');
    const delay = isSuccess ? 5000 : 8000;

    setTimeout(() => {
      flash.style.transition = 'opacity 300ms ease, transform 300ms ease';
      flash.style.opacity = '0';
      flash.style.transform = 'translateY(-8px)';
      setTimeout(() => flash.remove(), 300);
    }, delay);
  });

  // ── NAVBAR SCROLL SHADOW ─────────────────────────────────────────────
  const navbar = document.querySelector('.navbar');
  const updateNavShadow = () => {
    if (window.scrollY > 8) {
      navbar?.style.setProperty('box-shadow', '0 2px 16px rgba(26,23,20,.08)');
    } else {
      navbar?.style.setProperty('box-shadow', 'none');
    }
  };
  window.addEventListener('scroll', updateNavShadow, { passive: true });
  updateNavShadow();

  // ── ACTIVE NAV LINK HIGHLIGHTING ─────────────────────────────────────
  // Add 'active' class to nav links matching the current URL
  const currentPath = window.location.pathname;
  document.querySelectorAll('.nav-link[href]').forEach(link => {
    if (link.getAttribute('href') === currentPath) {
      link.classList.add('active');
    }
  });

  // ── TEXTAREA AUTO-RESIZE ─────────────────────────────────────────────
  // Make textareas grow as user types (nice UX for comment boxes)
  document.querySelectorAll('textarea.comment-textarea').forEach(ta => {
    ta.addEventListener('input', function () {
      this.style.height = 'auto';
      this.style.height = Math.min(this.scrollHeight, 300) + 'px';
    });
  });

  // ── CONFIRM DELETE FORMS ─────────────────────────────────────────────
  // Handled inline via onsubmit="return confirm('...')" in templates,
  // but this provides a fallback for any forms with data-confirm attribute.
  document.querySelectorAll('[data-confirm]').forEach(el => {
    el.addEventListener('click', (e) => {
      if (!confirm(el.dataset.confirm)) {
        e.preventDefault();
      }
    });
  });

  // ── COPY CODE BLOCKS ─────────────────────────────────────────────────
  document.querySelectorAll('.post-content pre').forEach(pre => {
    const btn = document.createElement('button');
    btn.className = 'copy-code-btn';
    btn.textContent = 'Copy';
    btn.style.cssText = `
      position: absolute; top: 8px; right: 8px;
      padding: 2px 8px; font-size: 11px;
      background: rgba(255,255,255,.1); color: #ccc;
      border: 1px solid rgba(255,255,255,.15);
      border-radius: 4px; cursor: pointer;
    `;
    pre.style.position = 'relative';
    pre.appendChild(btn);

    btn.addEventListener('click', async () => {
      const code = pre.querySelector('code');
      await navigator.clipboard.writeText(code?.textContent || pre.textContent);
      btn.textContent = 'Copied!';
      setTimeout(() => { btn.textContent = 'Copy'; }, 2000);
    });
  });

  // ── SEARCH KEYBOARD SHORTCUT ─────────────────────────────────────────
  // Press '/' to focus search input (if on search page)
  document.addEventListener('keydown', (e) => {
    if (e.key === '/' && document.activeElement.tagName !== 'INPUT' && document.activeElement.tagName !== 'TEXTAREA') {
      const searchInput = document.querySelector('.search-input-large');
      if (searchInput) {
        e.preventDefault();
        searchInput.focus();
      }
    }
  });

});
