#!/usr/bin/env node
/**
 * Render the lucide icons used by the deck to standalone SVG files with an
 * explicit stroke colour (PowerPoint does not resolve `currentColor`).
 * Output: assets/icons/<name>-<hex>.svg
 * Usage: node make_icons.mjs
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(path.join(HERE, '..', 'frontend', 'package.json'));
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const lucide = require('lucide-react');

const OUT = path.join(HERE, 'assets', 'icons');
mkdirSync(OUT, { recursive: true });

// [component name, colours it is needed in]
const ICONS = [
  ['ShieldCheck', ['10B981', 'F8FAFC']],
  ['ShieldAlert', ['F59E0B', 'F43F5E']],
  ['MessageCircle', ['38BDF8']],
  ['PhoneCall', ['2DD4BF']],
  ['BellRing', ['F59E0B']],
  ['Contact', ['F8FAFC', '38BDF8']],
  ['GitCommitHorizontal', ['38BDF8']],
  ['Bot', ['10B981']],
  ['IndianRupee', ['10B981', 'F59E0B', 'F43F5E']],
  ['Truck', ['F43F5E', 'F59E0B']],
  ['Camera', ['F43F5E']],
  ['UserRound', ['F8FAFC', 'F59E0B']],
  ['Route', ['10B981']],
  ['Lock', ['38BDF8']],
  ['Copy', ['F43F5E']],
  ['MessageSquareOff', ['94A3B8']],
  ['MapPinOff', ['F59E0B']],
  ['FileCheck2', ['38BDF8']],
  ['PackageCheck', ['10B981']],
  ['Server', ['38BDF8']],
  ['LayoutDashboard', ['10B981']],
  ['Database', ['94A3B8']],
  ['Workflow', ['10B981']],
  ['ListChecks', ['10B981']],
  ['Tag', ['38BDF8']],
  ['SlidersHorizontal', ['38BDF8']],
  ['Github', ['F8FAFC']],
  ['Timer', ['F59E0B']],
  ['Mic', ['2DD4BF']],
  ['CircleCheck', ['10B981']],
  ['TriangleAlert', ['F59E0B']],
  ['Wallet', ['10B981']],
  ['Calculator', ['38BDF8']],
  ['CreditCard', ['10B981']],
  ['MapPin', ['F59E0B']],
  ['Eye', ['38BDF8']],
  ['ScanSearch', ['F43F5E']],
  ['FlaskConical', ['94A3B8']],
  ['Store', ['F8FAFC']],
];

let count = 0;
for (const [name, colours] of ICONS) {
  const Icon = lucide[name];
  if (!Icon) {
    console.warn(`missing icon ${name}`);
    continue;
  }
  for (const hex of colours) {
    let markup = renderToStaticMarkup(
      React.createElement(Icon, { size: 96, color: `#${hex}`, strokeWidth: 1.75 }),
    );
    // React already emits xmlns; a second copy makes the XML invalid for PowerPoint.
    if (!markup.includes('xmlns=')) markup = markup.replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" ');
    const slug = name.replace(/([a-z0-9])([A-Z])/g, '$1-$2').toLowerCase();
    writeFileSync(path.join(OUT, `${slug}-${hex}.svg`), markup);
    count += 1;
  }
}
console.log(`Wrote ${count} icons to ${OUT}`);
