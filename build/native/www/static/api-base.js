/* Resolve same-origin PWA requests or an explicitly configured HTTPS API for native shells. */
(function (root, factory) {
  'use strict';
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.FX_API = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  function normalizeBase(configured, locationLike) {
    const candidate = String(configured || '').trim();
    if (candidate) {
      let parsed;
      try { parsed = new URL(candidate); } catch (_) {
        throw new Error('آدرس API تنظیم‌شده معتبر نیست؛ فقط مبدأ HTTPS مجاز است.');
      }
      if (parsed.protocol !== 'https:' || parsed.username || parsed.password ||
          parsed.pathname !== '/' || parsed.search || parsed.hash) {
        throw new Error('آدرس API باید فقط مبدأ HTTPS باشد و نباید مسیر، نام کاربری یا رمز داشته باشد.');
      }
      return parsed.origin;
    }

    const protocol = String(locationLike && locationLike.protocol || '');
    const origin = String(locationLike && locationLike.origin || '');
    if ((protocol === 'https:' || protocol === 'http:') && origin) return origin;
    throw new Error('آدرس امن API برای نسخه اندروید تنظیم نشده است.');
  }

  function resolveApiUrl(path, options) {
    const opts = options || {};
    const requested = String(path || '');
    if (!requested.startsWith('/api/') || requested.startsWith('//') || requested.includes('\\')) {
      throw new Error('مسیر درخواست API مجاز نیست.');
    }
    const config = opts.config || {};
    if (config.offlineMode === true || config.backendStatus === 'not_configured') {
      throw new Error('سرور تحلیل هنوز راه‌اندازی نشده است؛ این نسخه فقط پیش‌نمایش آفلاین است و سیگنال زنده ارائه نمی‌کند.');
    }
    const locationLike = opts.location || (typeof location !== 'undefined' ? location : {});
    const base = normalizeBase(config.apiBaseUrl, locationLike);
    const result = new URL(requested, base);
    if (result.origin !== base || !result.pathname.startsWith('/api/')) {
      throw new Error('مقصد درخواست API خارج از مبدأ مجاز است.');
    }
    return result.toString();
  }

  return Object.freeze({ normalizeBase, resolveApiUrl });
});
