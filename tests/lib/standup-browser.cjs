// Headless CDP over owned pipes; no browser driver or external requests.
const {spawn} = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const [url, profile, screenshot] = process.argv.slice(2);
const width = Number(process.argv[5] || 400);
const chrome = spawn(process.env.LCARS_TEST_CHROME ||
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', [
  '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
  '--disable-background-networking', '--disable-component-update',
  '--disable-sync', '--disable-extensions', '--metrics-recording-only', '--no-proxy-server',
  '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
  `--user-data-dir=${profile}`, '--remote-debugging-pipe', 'about:blank'
], {stdio: ['ignore', 'ignore', 'pipe', 'pipe', 'pipe']});
let seq = 0, buffer = '', sessionId;
const pending = new Map();
let errors = '';
chrome.stderr.on('data', data => { errors += data; });
chrome.stdio[4].on('data', data => {
  buffer += data;
  for (let end; (end = buffer.indexOf('\0')) >= 0;) {
    const message = JSON.parse(buffer.slice(0, end));
    buffer = buffer.slice(end + 1);
    if (pending.has(message.id)) {
      const {resolve, reject} = pending.get(message.id);
      pending.delete(message.id);
      message.error ? reject(new Error(JSON.stringify(message.error))) : resolve(message.result);
    }
  }
});
chrome.on('exit', code => {
  for (const {reject} of pending.values())
    reject(new Error(`Chrome exited ${code}: ${errors}`));
});
function call(method, params = {}, session = sessionId) {
  return new Promise((resolve, reject) => {
    const id = ++seq;
    pending.set(id, {resolve, reject});
    chrome.stdio[3].write(JSON.stringify({id, method, params, sessionId: session}) + '\0');
  });
}
async function evaluate(expression) {
  const result = await call('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
  if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
  return result.result.value;
}
(async () => {
  try {
    const {targetId} = await call('Target.createTarget', {url: 'about:blank'});
    ({sessionId} = await call('Target.attachToTarget', {targetId, flatten: true}));
    await call('Page.enable');
    await call('Emulation.setDeviceMetricsOverride', {
      width, height: 900, deviceScaleFactor: 1, mobile: false
    });
    const navigation = await call('Page.navigate', {url});
    if (navigation.errorText) throw new Error(navigation.errorText);
    for (let n = 0; n < 100; n++) {
      if (await evaluate(`location.href === ${JSON.stringify(url)} &&
          document.readyState === 'complete'`)) break;
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    // Lazy images below the fold are loaded explicitly, without changing their markup.
    await evaluate(`Promise.all([...document.images].map(i => {
      i.loading = 'eager'; return i.decode().catch(() => null);
    }))`);
    const metrics = await evaluate(`(() => {
      const rect = document.querySelector('.col')?.getBoundingClientRect();
      const srcs = [...document.querySelectorAll('[src]')].map(i => ({
        src: i.getAttribute('src'), resolved: i.src,
        loaded: i.tagName === 'IMG' ? i.complete && i.naturalWidth > 0 : false
      }));
      const sections = [...document.querySelectorAll('h2')].map(e => e.textContent.trim());
      const cap = document.querySelector('.cap'), rail = document.querySelector('.rail');
      const foot = document.querySelector('.foot-cap'), bar = document.querySelector('.cap .bar');
      const filler = rail.querySelector('.fill');
      const fillerStyle = filler ? getComputedStyle(filler) : getComputedStyle(rail, '::after');
      const railSegments = [...rail.querySelectorAll('i')].map(e => {
        const r = e.getBoundingClientRect(), s = getComputedStyle(e);
        return {top:r.top, bottom:r.bottom, width:r.width, height:r.height,
          color:s.backgroundColor, display:s.display, visibility:s.visibility,
          opacity:Number(s.opacity), number:e.textContent.trim()};
      });
      function splitWords(selector) {
        const split = [];
        for (const header of document.querySelectorAll(selector)) {
          const walker = document.createTreeWalker(header, NodeFilter.SHOW_TEXT);
          for (let node; (node = walker.nextNode());) {
            for (const match of node.textContent.matchAll(/\\S+/g)) {
              const range = document.createRange();
              range.setStart(node, match.index);
              range.setEnd(node, match.index + match[0].length);
              const lines = [...new Set([...range.getClientRects()]
                .filter(r => r.width > 0 && r.height > 0).map(r => Math.round(r.y)))];
              if (lines.length > 1) split.push({word: match[0], lines});
            }
          }
        }
        return split;
      }
      const splitHeaderWords = splitWords('h1,h2,h3,th,dt');
      const splitBodyWords = splitWords('tbody td');
      const rgba = color => {
        const values = color.match(/[\\d.]+/g).map(Number);
        return [...values.slice(0, 3), values[3] ?? 1];
      };
      const over = (front, back) => [
        ...front.slice(0, 3).map((v, i) => v * front[3] + back[i] * (1 - front[3])), 1
      ];
      const luminance = color => color.slice(0, 3).map(v => {
        v /= 255;
        return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4;
      }).reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
      const contrast = [], unsupportedContrast = [];
      const textWalker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      for (let node; (node = textWalker.nextNode());) {
        if (!node.textContent.trim()) continue;
        const element = node.parentElement, style = getComputedStyle(element);
        if (style.visibility !== 'visible') continue;
        const range = document.createRange();
        range.selectNodeContents(node);
        const chain = [];
        for (let e = element; e; e = e.parentElement) chain.unshift(e);
        if (chain.some(e => Number(getComputedStyle(e).opacity) === 0)) continue;
        for (const r of range.getClientRects()) {
          if (!r.width || !r.height) continue;
          const x = r.x + r.width / 2, y = r.y + r.height / 2;
          const layers = chain.map(e => {
            const s = getComputedStyle(e), box = e.getBoundingClientRect();
            if (s.backgroundImage !== 'none' || s.mixBlendMode !== 'normal' ||
                s.filter !== 'none')
              unsupportedContrast.push(e.tagName + '.' + e.className);
            let background = rgba(s.backgroundColor);
            // Absolutely positioned bar text is painted on the elbow's border.
            for (const [edge, inside] of [
              ['Top', y < box.top + parseFloat(s.borderTopWidth)],
              ['Bottom', y > box.bottom - parseFloat(s.borderBottomWidth)],
              ['Left', x < box.left + parseFloat(s.borderLeftWidth)],
              ['Right', x > box.right - parseFloat(s.borderRightWidth)]
            ]) {
              if (inside && x >= box.left && x <= box.right &&
                  y >= box.top && y <= box.bottom &&
                  !['none', 'hidden'].includes(s['border' + edge + 'Style']))
                background = over(rgba(s['border' + edge + 'Color']), background);
            }
            return {background, opacity:Number(s.opacity)};
          });
          function painted(text) {
            function layer(i, backdrop) {
              if (i === layers.length) return text ? over(rgba(style.color), backdrop) : backdrop;
              const {background, opacity} = layers[i];
              const result = layer(i + 1, over(background, backdrop));
              return over([...result.slice(0, 3), opacity], backdrop);
            }
            return layer(0, [255, 255, 255, 1]);
          }
          const background = painted(false), foreground = painted(true);
          const a = luminance(background), b = luminance(foreground);
          contrast.push({text:node.textContent.trim(), tag:element.tagName,
            captionIndex:element.tagName === 'FIGCAPTION'
              ? [...document.querySelectorAll('figcaption')].indexOf(element) : null,
            rect:{x:r.x, y:r.y, width:r.width, height:r.height},
            foreground:foreground.slice(0, 3), background:background.slice(0, 3),
            ratio:(Math.max(a, b) + .05) / (Math.min(a, b) + .05)});
        }
      }
      const tableOverflow = [...document.querySelectorAll('.scroll,table,td,td *')]
        .filter(e => e.clientWidth > 0 && e.scrollWidth > e.clientWidth + 1 &&
          !['auto', 'scroll'].includes(getComputedStyle(e).overflowX))
        .map(e => ({tag:e.tagName, class:e.className, text:e.textContent.trim().slice(0, 100),
          client:e.clientWidth, scroll:e.scrollWidth}));
      return {viewport: innerWidth, clientWidth: document.documentElement.clientWidth,
        reading: {
          headings: [...document.querySelectorAll('main h2')].map(e => e.textContent.trim()),
          railBeforeContent: !!(rail.compareDocumentPosition(document.querySelector('main h2')) &
            Node.DOCUMENT_POSITION_FOLLOWING),
          firstHeadingTop: document.querySelector('main h2').getBoundingClientRect().top,
          railTop: rail.getBoundingClientRect().top,
          waits: [...document.querySelectorAll('table[data-waits] tbody tr')].map(row => ({
            id: row.dataset.mission,
            actionToken: row.dataset.action,
            cells: [...row.cells].map(cell => cell.innerText.trim()),
            duration: row.querySelector('[data-duration]')?.textContent
          })),
          scope: [...document.querySelectorAll('details[data-scope]')].map(e => ({
            summary: e.querySelector('summary').innerText,
            open: e.open,
            ids: [...e.querySelectorAll('li')].map(li => li.textContent.trim())
          })),
          figures: [...document.querySelectorAll('[data-figure]')].map(e => ({
            key: e.dataset.figure,
            line: e.querySelector('.figure-line')?.innerText,
            fragments: e.querySelector('.figure-line')?.childElementCount,
            provenance: !!e.querySelector('a[href="standup.json"]')
          })),
          picturesAfterSummary: [...document.images].every(image =>
            !!(document.querySelector('[data-figure]').compareDocumentPosition(image) &
              Node.DOCUMENT_POSITION_FOLLOWING) &&
            (!document.querySelector('[data-waits]') ||
             (document.querySelector('[data-waits]').compareDocumentPosition(image) &
              Node.DOCUMENT_POSITION_FOLLOWING))),
          picturesBelowTable: [...document.images].every(image =>
            !document.querySelector('[data-waits]') ||
            image.getBoundingClientRect().top >
              document.querySelector('[data-waits]').getBoundingClientRect().bottom)
        },
        visibleText: document.body.innerText, splitHeaderWords, splitBodyWords,
        contrast, unsupportedContrast, tableOverflow,
        fields: [...document.querySelectorAll('.fields dt')].map(e => ({
          label:e.textContent, text:e.nextElementSibling.innerText,
          items:[...e.nextElementSibling.querySelectorAll('dt')].map(d => d.textContent)
        })),
        tables: [...document.querySelectorAll('table')].map(t =>
          [...t.rows].map(r => [...r.cells].map(c => c.textContent.trim()))),
        width: document.documentElement.scrollWidth,
        left: rect?.left, right: rect ? innerWidth - rect.right : null,
        rail: getComputedStyle(document.querySelector('.rail')).flexDirection,
        sections, srcs, posts: document.querySelectorAll('.post').length,
        geometry: {
          rail: rail.getBoundingClientRect().width, railRight: rail.getBoundingClientRect().right,
          railTop: rail.getBoundingClientRect().top,
          railBottom: rail.getBoundingClientRect().bottom,
          railHeight: rail.getBoundingClientRect().height,
          contentHeight: rect.height, contentBottom: rect.bottom,
          footTop: foot.getBoundingClientRect().top,
          railSegments, fillerHeight: fillerStyle.height, fillerColor: fillerStyle.backgroundColor,
          capLeft: cap.getBoundingClientRect().left,
          stroke: parseFloat(getComputedStyle(cap).borderLeftWidth),
          footStroke: parseFloat(getComputedStyle(foot).borderLeftWidth),
          topStroke: parseFloat(getComputedStyle(cap).borderTopWidth),
          bar: bar.getBoundingClientRect().height,
          gap: parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--gap')),
          rounded: [...document.querySelectorAll('*')].filter(e => {
            const s = getComputedStyle(e);
            return ['borderTopLeftRadius','borderTopRightRadius','borderBottomLeftRadius',
              'borderBottomRightRadius'].some(p => parseFloat(s[p]) > 0);
          }).map(e => e.className)
        },
        pictures: [...document.querySelectorAll('.shots figure')].map(e => {
          const r = e.getBoundingClientRect();
          return {x:r.x, y:r.y, width:r.width, caption:e.querySelector('figcaption').textContent};
        })};
    })()`);
    if (screenshot && screenshot !== '-') {
      const {cssContentSize} = await call('Page.getLayoutMetrics');
      const result = await call('Page.captureScreenshot', {
        captureBeyondViewport: true,
        clip: {x: 0, y: 0, width: cssContentSize.width, height: cssContentSize.height, scale: 1}
      });
      fs.mkdirSync(path.dirname(screenshot), {recursive: true});
      fs.writeFileSync(screenshot, Buffer.from(result.data, 'base64'));
    }
    console.log(JSON.stringify(metrics));
  } finally {
    await call('Browser.close', {}, undefined).catch(() => {});
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
