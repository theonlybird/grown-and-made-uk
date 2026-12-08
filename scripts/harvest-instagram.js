#!/usr/bin/env node
/**
 * Grown and Made UK — Instagram Handle Harvester
 *
 * Crawls business websites to find missing Instagram profile URLs,
 * scores candidates for confidence, and saves a reviewable report to
 * .outreach/instagram-harvest.json.
 *
 * Usage:
 *   node scripts/harvest-instagram.js --since 2026-10-01            # Dry run for recent additions
 *   node scripts/harvest-instagram.js --since 2026-10-01 --apply    # Write high-confidence hits to businesses.json
 *   node scripts/harvest-instagram.js --all                         # Dry run for all missing Instagram links
 *   node scripts/harvest-instagram.js --only id1,id2                # Specific business IDs
 *   node scripts/harvest-instagram.js --concurrency 12              # Concurrency (default: 10)
 */

const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const ROOT = path.join(__dirname, '..');
const DATA_FILE = path.join(ROOT, 'data', 'businesses.json');
const OUT_DIR = path.join(ROOT, '.outreach');
const REPORT_FILE = path.join(OUT_DIR, 'instagram-harvest.json');

const USER_AGENT =
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 (GrownAndMade/1.0; contact: hello@grownandmade.uk)';
const TIMEOUT_MS = 8000;

const FALLBACK_PATHS = [
  '/contact',
  '/contact-us',
  '/about',
  '/about-us',
  '/pages/contact',
  '/pages/contact-us',
];

const RESERVED_PATHS = new Set([
  'p', 'reel', 'reels', 'stories', 'explore', 'accounts', 'tv', 'direct',
  'about', 'legal', 'developer', 'developers', 'share', 'sharer', 'sharer.php',
  'intent', 'embed', 'oauth', 'api', 'graphql', 'static', 'web', 'lite',
  'challenge', 'privacy', 'terms', 'help', 'press', 'blog', 'shop', 'channels',
  'ar', 'create', 'nametag', 'your_activity', 's', 'directory', 'download',
  'accounts', 'emails', 'session', 'login', 'signup', 'v1', 'v2', 'cdn',
  'favicon.ico', 'robots.txt', '_u', 'u', 'profile', 'profiles',
]);

const PLATFORM_HANDLES = new Set([
  'instagram', 'facebook', 'meta', 'shopify', 'squarespace', 'wix', 'wixsite',
  'wordpress', 'wordpressdotcom', 'webflow', 'elementor', 'woocommerce',
  'bigcommerce', 'godaddy', 'canva', 'etsy', 'folksy', 'notonthehighstreet',
  'klaviyo', 'mailchimp', 'trustpilot', 'stripe', 'paypal', 'klarna',
  'bbc', 'bbcfood', 'itv', 'guardian', 'vogue', 'britishvogue', 'countryliving',
  'countrylivinguk', 'google', 'apple', 'youtube', 'tiktok', 'pinterest',
  'twitter', 'linkedin', 'whatsapp', 'snapchat', 'threads', 'x', 'vimeo',
  'sumup', 'square', 'zettle', 'ecwid', 'bigcartel', 'bluepark', 'ekm',
  'create.net', 'ionos', 'fasthosts', '123reg', 'weebly', 'jimdo',
  'example', 'username', 'yourhandle', 'yourprofile', 'yourinstagram', 'handle',
]);

const FILE_EXT_RE = /\.(png|jpe?g|gif|svg|webp|avif|css|js|woff2?|ttf|eot|mp4|webm|pdf|zip|html?|php|xml|json|ico)$/i;

function parseArgs(argv) {
  const opts = {
    since: null,
    all: false,
    only: null,
    concurrency: 10,
    apply: false,
    minConfidence: 'high',
  };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--since' && argv[i + 1]) opts.since = argv[++i];
    else if (a === '--all') opts.all = true;
    else if (a === '--only' && argv[i + 1]) opts.only = new Set(argv[++i].split(',').map(s => s.trim()).filter(Boolean));
    else if (a === '--concurrency' && argv[i + 1]) opts.concurrency = Math.max(1, parseInt(argv[++i], 10) || 10);
    else if (a === '--apply') opts.apply = true;
    else if (a === '--min-confidence' && argv[i + 1]) opts.minConfidence = argv[++i];
  }
  return opts;
}

function getIdsAddedSince(sinceDate) {
  const commit = execFileSync(
    'git',
    ['rev-list', '-1', `--before=${sinceDate}`, 'HEAD', '--', 'data/businesses.json'],
    { cwd: ROOT, encoding: 'utf8' }
  ).trim();
  if (!commit) {
    throw new Error(`No git commit found before ${sinceDate} for data/businesses.json`);
  }
  const oldRaw = execFileSync('git', ['show', `${commit}:data/businesses.json`], {
    cwd: ROOT,
    encoding: 'utf8',
    maxBuffer: 20 * 1024 * 1024,
  });
  const oldIds = new Set(JSON.parse(oldRaw).map(b => b.id));
  return { commit, oldIds };
}

function cleanHandle(raw) {
  if (!raw || typeof raw !== 'string') return null;
  let s = raw.trim();
  // Unescape JSON slashes and HTML entities
  s = s.replace(/\\\//g, '/').replace(/&amp;/gi, '&');
  // Must be instagram.com or instagr.am URL
  const m = s.match(/(?:https?:\/\/)?(?:www\.|m\.)?(?:instagram\.com|instagr\.am)\/([^/?#"'\s<>\\)]+)/i);
  if (!m) return null;
  let handle = m[1].trim();
  // Handle /_u/username redirect format
  if (handle === '_u') {
    const m2 = s.match(/(?:instagram\.com|instagr\.am)\/_u\/([^/?#"'\s<>\\)]+)/i);
    if (!m2) return null;
    handle = m2[1].trim();
  }
  handle = handle.replace(/^@/, '').replace(/\/+$/, '').replace(/[.,;:!?)]+$/, '');
  const lower = handle.toLowerCase();

  if (!lower || lower.length < 2 || lower.length > 30) return null;
  if (RESERVED_PATHS.has(lower) || PLATFORM_HANDLES.has(lower)) return null;
  if (FILE_EXT_RE.test(lower)) return null;
  if (!/^[a-z0-9._]+$/.test(lower)) return null;
  if (lower.startsWith('.') || lower.endsWith('.') || lower.includes('..')) return null;

  return lower;
}

function normaliseTokens(str) {
  return (str || '')
    .toLowerCase()
    .replace(/&/g, ' and ')
    .replace(/[^a-z0-9]+/g, ' ')
    .split(/\s+/)
    .filter(t => t.length >= 2 && !['the', 'and', 'ltd', 'limited', 'co', 'uk', 'of', 'by', 'at', 'in', 'www', 'com', 'org', 'net', 'shop', 'store'].includes(t));
}

function similarityScore(handle, business) {
  const hFlat = handle.replace(/[._]/g, '');
  let domainSlug = '';
  try {
    const u = new URL(business.website);
    domainSlug = u.hostname.replace(/^www\./, '').split('.')[0].toLowerCase().replace(/[^a-z0-9]/g, '');
  } catch (_) {}

  const nameFlat = (business.name || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  const nameTokens = normaliseTokens(business.name);
  const domainTokens = normaliseTokens(domainSlug);

  let score = 0;
  if (domainSlug && hFlat === domainSlug) score += 60;
  else if (domainSlug && domainSlug.length >= 4 && (hFlat.includes(domainSlug) || domainSlug.includes(hFlat))) score += 45;

  if (nameFlat && hFlat === nameFlat) score += 60;
  else if (nameFlat && nameFlat.length >= 4 && (hFlat.includes(nameFlat) || nameFlat.includes(hFlat))) score += 40;

  let matchedTokens = 0;
  for (const tok of nameTokens) {
    if (tok.length >= 3 && hFlat.includes(tok)) matchedTokens++;
  }
  if (nameTokens.length > 0 && matchedTokens > 0) {
    score += Math.min(35, matchedTokens * 15);
  }
  for (const tok of domainTokens) {
    if (tok.length >= 4 && hFlat.includes(tok)) score += 10;
  }
  return score;
}

function extractCandidates(html, pagePath) {
  const found = new Map(); // handle -> { score, sources: Set, count }
  if (!html) return found;

  function add(handle, pts, source) {
    if (!handle) return;
    let entry = found.get(handle);
    if (!entry) {
      entry = { handle, score: 0, sources: new Set(), count: 0 };
      found.set(handle, entry);
    }
    entry.count++;
    if (!entry.sources.has(source)) {
      entry.sources.add(source);
      entry.score += pts;
    }
  }

  // 1. JSON-LD sameAs
  const jsonLdRe = /<script[^>]+type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/gi;
  let m;
  while ((m = jsonLdRe.exec(html)) !== null) {
    const block = m[1];
    const urlMatches = block.match(/https?:\\?\/\\?\/(?:www\.|m\.)?(?:instagram\.com|instagr\.am)\\?\/[^\s"'<>\\]+/gi) || [];
    for (const u of urlMatches) {
      add(cleanHandle(u), 80, `${pagePath || '/'}:jsonld`);
    }
  }

  // 2. Footer / header / nav anchor links
  const regionRe = /<(footer|header|nav)\b[^>]*>([\s\S]*?)<\/\1>/gi;
  while ((m = regionRe.exec(html)) !== null) {
    const tag = m[1].toLowerCase();
    const block = m[2];
    const hrefRe = /href=["']([^"']*(?:instagram\.com|instagr\.am)\/[^"']*)["']/gi;
    let hm;
    while ((hm = hrefRe.exec(block)) !== null) {
      add(cleanHandle(hm[1]), tag === 'footer' ? 50 : 45, `${pagePath || '/'}:${tag}`);
    }
  }

  // 3. Any <a href="...instagram.com/...">
  const allHrefRe = /<a\b[^>]*href=["']([^"']*(?:instagram\.com|instagr\.am)\/[^"']*)["'][^>]*>/gi;
  while ((m = allHrefRe.exec(html)) !== null) {
    const fullTag = m[0];
    const href = m[1];
    // Skip share links or obvious blog/post links
    if (/\/(p|reel|reels|stories|explore|share|sharer)\//i.test(href)) continue;
    const isSocial = /instagram|social|follow/i.test(fullTag);
    add(cleanHandle(href), isSocial ? 35 : 25, `${pagePath || '/'}:anchor`);
  }

  // 4. Raw URLs in HTML/scripts (lower weight, fallback for JS-rendered configs)
  const rawRe = /https?:\\?\/\\?\/(?:www\.|m\.)?(?:instagram\.com|instagr\.am)\\?\/[a-zA-Z0-9._-]{2,35}\/?/gi;
  while ((m = rawRe.exec(html)) !== null) {
    add(cleanHandle(m[0]), 10, `${pagePath || '/'}:raw`);
  }

  return found;
}

async function fetchHtml(url) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(url, {
      headers: {
        'User-Agent': USER_AGENT,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'en-GB,en;q=0.9',
      },
      redirect: 'follow',
      signal: controller.signal,
    });
    if (!res.ok) return { ok: false, status: res.status, html: null };
    const ct = res.headers.get('content-type') || '';
    if (!ct.includes('html') && !ct.includes('xml') && !ct.includes('text')) {
      return { ok: false, status: res.status, html: null };
    }
    const text = await res.text();
    return { ok: true, status: res.status, html: text.slice(0, 600000), finalUrl: res.url };
  } catch (err) {
    return { ok: false, error: err.name === 'AbortError' ? 'timeout' : err.message, html: null };
  } finally {
    clearTimeout(timer);
  }
}

async function harvestOne(business) {
  const result = {
    id: business.id,
    name: business.name,
    website: business.website || '',
    category: business.category,
    tier: business.tier,
    town: business.town,
    status: 'not_found',
    instagram: null,
    handle: null,
    confidence: 'none',
    score: 0,
    sources: [],
    all_candidates: [],
    note: null,
  };

  if (!business.website) {
    result.status = 'no_website';
    return result;
  }

  // If the business website itself is an Instagram URL
  if (/instagram\.com/i.test(business.website)) {
    const h = cleanHandle(business.website);
    if (h) {
      result.status = 'found';
      result.handle = h;
      result.instagram = `https://www.instagram.com/${h}/`;
      result.confidence = 'high';
      result.score = 150;
      result.sources = ['website_field'];
      return result;
    }
  }

  // Skip Facebook-only websites (Facebook blocks scraping)
  if (/facebook\.com/i.test(business.website)) {
    result.status = 'facebook_only';
    result.note = 'Website is a Facebook page; cannot scrape automatically';
    return result;
  }

  let baseUrl;
  try {
    const u = new URL(business.website);
    baseUrl = `${u.protocol}//${u.host}`;
  } catch (_) {
    result.status = 'invalid_url';
    return result;
  }

  const merged = new Map();

  function mergeMap(m) {
    for (const [h, info] of m.entries()) {
      let cur = merged.get(h);
      if (!cur) {
        cur = { handle: h, score: 0, sources: new Set(), count: 0 };
        merged.set(h, cur);
      }
      cur.count += info.count;
      for (const s of info.sources) {
        if (!cur.sources.has(s)) {
          cur.sources.add(s);
          cur.score += info.score / info.sources.size;
        }
      }
    }
  }

  // Fetch exact website URL first (might have a path like /farm-shop)
  const homeRes = await fetchHtml(business.website);
  if (!homeRes.ok) {
    result.note = homeRes.error ? `Homepage error: ${homeRes.error}` : `Homepage HTTP ${homeRes.status}`;
  } else {
    mergeMap(extractCandidates(homeRes.html, '/'));
  }

  // If no strong candidate from homepage, try a couple of fallback pages
  const bestAfterHome = rankCandidates(merged, business)[0];
  if (!bestAfterHome || bestAfterHome.totalScore < 70) {
    for (const p of FALLBACK_PATHS) {
      const r = await fetchHtml(baseUrl + p);
      if (r.ok) {
        mergeMap(extractCandidates(r.html, p));
        const bestNow = rankCandidates(merged, business)[0];
        if (bestNow && bestNow.totalScore >= 85) break;
      }
    }
  }

  const ranked = rankCandidates(merged, business);
  result.all_candidates = ranked.slice(0, 5).map(c => ({
    handle: c.handle,
    url: `https://www.instagram.com/${c.handle}/`,
    totalScore: Math.round(c.totalScore),
    baseScore: Math.round(c.score),
    simScore: Math.round(c.simScore),
    count: c.count,
    sources: [...c.sources],
  }));

  if (ranked.length === 0) {
    result.status = homeRes.ok ? 'not_found' : 'fetch_failed';
    return result;
  }

  const top = ranked[0];
  result.status = 'found';
  result.handle = top.handle;
  result.instagram = `https://www.instagram.com/${top.handle}/`;
  result.score = Math.round(top.totalScore);
  result.sources = [...top.sources];

  // Confidence rules:
  // high: either strong name/domain similarity + real link/jsonld, OR jsonld/footer/header link when it's the sole candidate
  const hasStructured = [...top.sources].some(s => /:(jsonld|footer|header|nav|anchor)$/.test(s));
  const hasStrongPlacement = [...top.sources].some(s => /:(jsonld|footer|header|nav)$/.test(s));

  if (hasStructured && top.simScore >= 15) {
    result.confidence = 'high';
  } else if (hasStrongPlacement && ranked.length === 1) {
    result.confidence = 'high';
  } else if (top.simScore >= 40) {
    result.confidence = 'high';
  } else if (hasStructured) {
    result.confidence = 'medium';
  } else {
    result.confidence = 'low';
  }

  // Flag if multiple distinct handles exist with close scores
  if (ranked.length > 1 && ranked[1].totalScore >= top.totalScore - 15 && top.simScore < 40) {
    result.confidence = 'medium';
    result.note = `Multiple handles found: ${ranked.slice(0, 3).map(r => '@' + r.handle).join(', ')}`;
  }

  return result;
}

function rankCandidates(merged, business) {
  const list = [];
  for (const entry of merged.values()) {
    const simScore = similarityScore(entry.handle, business);
    // Small bonus for appearing multiple times on the page
    const freqBonus = Math.min(15, (entry.count - 1) * 5);
    list.push({
      ...entry,
      simScore,
      totalScore: entry.score + simScore + freqBonus,
    });
  }
  list.sort((a, b) => b.totalScore - a.totalScore);
  return list;
}

async function runPool(items, concurrency, fn) {
  const results = new Array(items.length);
  let idx = 0;
  let done = 0;
  const workers = Array.from({ length: Math.min(concurrency, items.length) }, async () => {
    while (idx < items.length) {
      const i = idx++;
      results[i] = await fn(items[i]);
      done++;
      const r = results[i];
      const tag =
        r.status === 'found'
          ? `[${r.confidence.toUpperCase()}] @${r.handle}`
          : `[${r.status}]`;
      process.stdout.write(`(${done}/${items.length}) ${r.name} -> ${tag}\n`);
    }
  });
  await Promise.all(workers);
  return results;
}

async function main() {
  const opts = parseArgs(process.argv);
  const businesses = JSON.parse(fs.readFileSync(DATA_FILE, 'utf8'));

  let targets = businesses.filter(b => !(b.instagram || '').trim());
  let scopeLabel = 'all missing';

  if (opts.only) {
    targets = businesses.filter(b => opts.only.has(b.id));
    scopeLabel = `only (${targets.length})`;
  } else if (opts.since) {
    const { commit, oldIds } = getIdsAddedSince(opts.since);
    targets = targets.filter(b => !oldIds.has(b.id));
    scopeLabel = `added since ${opts.since} (base ${commit.slice(0, 7)})`;
  } else if (!opts.all) {
    console.error('Specify --since YYYY-MM-DD, --all, or --only id1,id2');
    process.exit(1);
  }

  console.log(`Harvesting Instagram URLs for ${targets.length} businesses (${scopeLabel})...`);
  const results = await runPool(targets, opts.concurrency, harvestOne);

  const high = results.filter(r => r.status === 'found' && r.confidence === 'high');
  const medium = results.filter(r => r.status === 'found' && r.confidence === 'medium');
  const low = results.filter(r => r.status === 'found' && r.confidence === 'low');
  const missing = results.filter(r => r.status !== 'found');

  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.writeFileSync(
    REPORT_FILE,
    JSON.stringify(
      {
        generated_at: new Date().toISOString(),
        scope: scopeLabel,
        summary: {
          scanned: results.length,
          high: high.length,
          medium: medium.length,
          low: low.length,
          not_found: missing.length,
        },
        results,
      },
      null,
      2
    ) + '\n'
  );

  console.log('\n--- Summary ---');
  console.log(`Scanned:   ${results.length}`);
  console.log(`High conf: ${high.length}`);
  console.log(`Med conf:  ${medium.length}`);
  console.log(`Low conf:  ${low.length}`);
  console.log(`Not found: ${missing.length}`);
  console.log(`Report saved to ${path.relative(ROOT, REPORT_FILE)}`);

  if (opts.apply) {
    const allowed = new Set(opts.minConfidence === 'medium' ? ['high', 'medium'] : ['high']);
    const updates = new Map(
      results.filter(r => r.status === 'found' && allowed.has(r.confidence)).map(r => [r.id, r.instagram])
    );
    let updatedCount = 0;
    for (const b of businesses) {
      if (updates.has(b.id) && !(b.instagram || '').trim()) {
        b.instagram = updates.get(b.id);
        updatedCount++;
      }
    }
    fs.writeFileSync(DATA_FILE, JSON.stringify(businesses, null, 2) + '\n');
    console.log(`Applied ${updatedCount} Instagram URLs to data/businesses.json`);
  }
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
