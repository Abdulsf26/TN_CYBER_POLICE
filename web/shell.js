'use strict';
/* The frame of the app: side menu, search, rows that open. Arrangement after the shadcn/ui sidebar (MIT). Icons by Lucide (ISC). */
const ICONS = {
"rotate-ccw": "<path d=\"M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8\"/><path d=\"M3 3v5h5\"/>",
"circle-stop": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><rect x=\"9\" y=\"9\" width=\"6\" height=\"6\" rx=\"1\"/>",
"zap": "<path d=\"M15.914 4a1.5 1.5 0 0 0-2.474-1.561l-9 9A1.5 1.5 0 0 0 5.5 14h4.002a.5.5 0 0 1 .471.666L8.086 20a1.5 1.5 0 0 0 2.475 1.56l9-9A1.5 1.5 0 0 0 18.5 10h-3.997a.5.5 0 0 1-.472-.667z\"/>",
"moon": "<path d=\"M20.985 12.486a9 9 0 1 1-9.473-9.472c.405-.022.617.46.402.803a6 6 0 0 0 8.268 8.268c.344-.215.825-.004.803.401\"/>",
"sun": "<circle cx=\"12\" cy=\"12\" r=\"4\"/><path d=\"M12 2v2\"/><path d=\"M12 20v2\"/><path d=\"m4.93 4.93 1.41 1.41\"/><path d=\"m17.66 17.66 1.41 1.41\"/><path d=\"M2 12h2\"/><path d=\"M20 12h2\"/><path d=\"m6.34 17.66-1.41 1.41\"/><path d=\"m19.07 4.93-1.41 1.41\"/>",
"square-pen": "<path d=\"M12 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7\"/><path d=\"M18.375 2.625a1 1 0 0 1 3 3l-9.013 9.014a2 2 0 0 1-.853.505l-2.873.84a.5.5 0 0 1-.62-.62l.84-2.873a2 2 0 0 1 .506-.852z\"/>",
"table-2": "<path d=\"M3 9h18\"/><path d=\"M9 3v18\"/><rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\"/>",
"fingerprint": "<path d=\"M12 10a2 2 0 0 0-2 2c0 1.02-.1 2.51-.26 4\"/><path d=\"M14 13.12c0 2.38 0 6.38-1 8.88\"/><path d=\"M17.29 21.02c.12-.6.43-2.3.5-3.02\"/><path d=\"M2 12a10 10 0 0 1 18-6\"/><path d=\"M2 16h.01\"/><path d=\"M21.8 16c.2-2 .131-5.354 0-6\"/><path d=\"M5 19.5C5.5 18 6 15 6 12a6 6 0 0 1 .34-2\"/><path d=\"M8.65 22c.21-.66.45-1.32.57-2\"/><path d=\"M9 6.8a6 6 0 0 1 9 5.2v2\"/>",
"arrow-right": "<path d=\"M5 12h14\"/><path d=\"m12 5 7 7-7 7\"/>",
"building-2": "<path d=\"M10 12h4\"/><path d=\"M10 8h4\"/><path d=\"M14 21v-3a2 2 0 0 0-4 0v3\"/><path d=\"M6 10H4a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-2\"/><path d=\"M6 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16\"/>",
"chevron-down": "<path d=\"m6 9 6 6 6-6\"/>",
"chevron-right": "<path d=\"m9 18 6-6-6-6\"/>",
"chevrons-up-down": "<path d=\"m7 15 5 5 5-5\"/><path d=\"m7 9 5-5 5 5\"/>",
"cpu": "<path d=\"M12 20v2\"/><path d=\"M12 2v2\"/><path d=\"M17 20v2\"/><path d=\"M17 2v2\"/><path d=\"M2 12h2\"/><path d=\"M2 17h2\"/><path d=\"M2 7h2\"/><path d=\"M20 12h2\"/><path d=\"M20 17h2\"/><path d=\"M20 7h2\"/><path d=\"M7 20v2\"/><path d=\"M7 2v2\"/><rect x=\"4\" y=\"4\" width=\"16\" height=\"16\" rx=\"2\"/><rect x=\"8\" y=\"8\" width=\"8\" height=\"8\" rx=\"1\"/>",
"download": "<path d=\"M12 15V3\"/><path d=\"M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4\"/><path d=\"m7 10 5 5 5-5\"/>",
"external-link": "<path d=\"M15 3h6v6\"/><path d=\"M10 14 21 3\"/><path d=\"M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6\"/>",
"file-code": "<path d=\"M10 12.5 8 15l2 2.5\"/><path d=\"m14 12.5 2 2.5-2 2.5\"/><path d=\"M14 2v4a2 2 0 0 0 2 2h4\"/><path d=\"M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z\"/>",
"file-text": "<path d=\"M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z\"/><path d=\"M14 2v4a2 2 0 0 0 2 2h4\"/><path d=\"M10 9H8\"/><path d=\"M16 13H8\"/><path d=\"M16 17H8\"/>",
"files": "<path d=\"M15 2a2 2 0 0 1 1.414.586l4 4A2 2 0 0 1 21 8v7a2 2 0 0 1-2 2h-8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z\"/><path d=\"M15 2v4a2 2 0 0 0 2 2h4\"/><path d=\"M5 7a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h8a2 2 0 0 0 1.732-1\"/>",
"flag": "<path d=\"M4 22V4a1 1 0 0 1 .4-.8A6 6 0 0 1 8 2c3 0 5 2 7.333 2q2 0 3.067-.8A1 1 0 0 1 20 4v10a1 1 0 0 1-.4.8A6 6 0 0 1 16 16c-3 0-5-2-8-2a6 6 0 0 0-4 1.528\"/>",
"folder-open": "<path d=\"m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2\"/>",
"gauge": "<path d=\"m12 14 4-4\"/><path d=\"M3.34 19a10 10 0 1 1 17.32 0\"/>",
"globe": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20\"/><path d=\"M2 12h20\"/>",
"graduation-cap": "<path d=\"M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z\"/><path d=\"M22 10v6\"/><path d=\"M6 12.5V16a6 3 0 0 0 12 0v-3.5\"/>",
"house": "<path d=\"M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8\"/><path d=\"M3 10a2 2 0 0 1 .709-1.528l7-6a2 2 0 0 1 2.582 0l7 6A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z\"/>",
"image": "<rect width=\"18\" height=\"18\" x=\"3\" y=\"3\" rx=\"2\" ry=\"2\"/><circle cx=\"9\" cy=\"9\" r=\"2\"/><path d=\"m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21\"/>",
"info": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"M12 16v-4\"/><path d=\"M12 8h.01\"/>",
"key-round": "<path d=\"M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z\"/><circle cx=\"16.5\" cy=\"7.5\" r=\".5\" fill=\"currentColor\"/>",
"link": "<path d=\"M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71\"/><path d=\"M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71\"/>",
"list-checks": "<path d=\"M13 5h8\"/><path d=\"M13 12h8\"/><path d=\"M13 19h8\"/><path d=\"m3 17 2 2 4-4\"/><path d=\"m3 7 2 2 4-4\"/>",
"log-out": "<path d=\"m16 17 5-5-5-5\"/><path d=\"M21 12H9\"/><path d=\"M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4\"/>",
"menu": "<path d=\"M4 5h16\"/><path d=\"M4 12h16\"/><path d=\"M4 19h16\"/>",
"network": "<rect x=\"16\" y=\"16\" width=\"6\" height=\"6\" rx=\"1\"/><rect x=\"2\" y=\"16\" width=\"6\" height=\"6\" rx=\"1\"/><rect x=\"9\" y=\"2\" width=\"6\" height=\"6\" rx=\"1\"/><path d=\"M5 16v-3a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v3\"/><path d=\"M12 12V8\"/>",
"palette": "<path d=\"M12 22a1 1 0 0 1 0-20 10 9 0 0 1 10 9 5 5 0 0 1-5 5h-2.25a1.75 1.75 0 0 0-1.4 2.8l.3.4a1.75 1.75 0 0 1-1.4 2.8z\"/><circle cx=\"13.5\" cy=\"6.5\" r=\".5\" fill=\"currentColor\"/><circle cx=\"17.5\" cy=\"10.5\" r=\".5\" fill=\"currentColor\"/><circle cx=\"6.5\" cy=\"12.5\" r=\".5\" fill=\"currentColor\"/><circle cx=\"8.5\" cy=\"7.5\" r=\".5\" fill=\"currentColor\"/>",
"panel-left": "<rect width=\"18\" height=\"18\" x=\"3\" y=\"3\" rx=\"2\"/><path d=\"M9 3v18\"/>",
"plug": "<path d=\"M12 22v-5\"/><path d=\"M9 8V2\"/><path d=\"M15 8V2\"/><path d=\"M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8Z\"/>",
"plus": "<path d=\"M5 12h14\"/><path d=\"M12 5v14\"/>",
"radar": "<path d=\"M19.07 4.93A10 10 0 0 0 6.99 3.34\"/><path d=\"M4 6h.01\"/><path d=\"M2.29 9.62A10 10 0 1 0 21.31 8.35\"/><path d=\"M16.24 7.76A6 6 0 1 0 8.23 16.67\"/><path d=\"M12 18h.01\"/><path d=\"M17.99 11.66A6 6 0 0 1 15.77 16.67\"/><circle cx=\"12\" cy=\"12\" r=\"2\"/><path d=\"m13.41 10.59 5.66-5.66\"/>",
"refresh-cw": "<path d=\"M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8\"/><path d=\"M21 3v5h-5\"/><path d=\"M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16\"/><path d=\"M8 16H3v5\"/>",
"search": "<path d=\"m21 21-4.34-4.34\"/><circle cx=\"11\" cy=\"11\" r=\"8\"/>",
"settings": "<path d=\"M9.671 4.136a2.34 2.34 0 0 1 4.659 0 2.34 2.34 0 0 0 3.319 1.915 2.34 2.34 0 0 1 2.33 4.033 2.34 2.34 0 0 0 0 3.831 2.34 2.34 0 0 1-2.33 4.033 2.34 2.34 0 0 0-3.319 1.915 2.34 2.34 0 0 1-4.659 0 2.34 2.34 0 0 0-3.32-1.915 2.34 2.34 0 0 1-2.33-4.033 2.34 2.34 0 0 0 0-3.831A2.34 2.34 0 0 1 6.35 6.051a2.34 2.34 0 0 0 3.319-1.915\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/>",
"shield-ban": "<path d=\"M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z\"/><path d=\"m4.243 5.21 14.39 12.472\"/>",
"target": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><circle cx=\"12\" cy=\"12\" r=\"6\"/><circle cx=\"12\" cy=\"12\" r=\"2\"/>",
"ticket": "<path d=\"M2 9a3 3 0 0 1 0 6v2a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-2a3 3 0 0 1 0-6V7a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z\"/><path d=\"M13 5v2\"/><path d=\"M13 17v2\"/><path d=\"M13 11v2\"/>",
"type": "<path d=\"M12 4v16\"/><path d=\"M4 7V5a1 1 0 0 1 1-1h14a1 1 0 0 1 1 1v2\"/><path d=\"M9 20h6\"/>",
"user": "<path d=\"M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2\"/><circle cx=\"12\" cy=\"7\" r=\"4\"/>",
"users": "<path d=\"M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2\"/><path d=\"M16 3.128a4 4 0 0 1 0 7.744\"/><path d=\"M22 21v-2a4 4 0 0 0-3-3.87\"/><circle cx=\"9\" cy=\"7\" r=\"4\"/>",
"upload": "<path d=\"M12 3v12\"/><path d=\"m17 8-5-5-5 5\"/><path d=\"M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4\"/>",
"check": "<path d=\"M20 6 9 17l-5-5\"/>",
"triangle-alert": "<path d=\"m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3\"/><path d=\"M12 9v4\"/><path d=\"M12 17h.01\"/>",
"contact": "<path d=\"M16 2v2\"/><path d=\"M7 21v-2a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v2\"/><path d=\"M8 2v2\"/><circle cx=\"12\" cy=\"10\" r=\"3\"/><rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\"/>",
"clipboard-list": "<rect width=\"8\" height=\"4\" x=\"8\" y=\"2\" rx=\"1\" ry=\"1\"/><path d=\"M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2\"/><path d=\"M12 11h4\"/><path d=\"M12 16h4\"/><path d=\"M8 11h.01\"/><path d=\"M8 16h.01\"/>",
"images": "<path d=\"m22 11-1.296-1.296a2.4 2.4 0 0 0-3.408 0L11 16\"/><path d=\"M4 8a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2\"/><circle cx=\"13\" cy=\"7\" r=\"1\" fill=\"currentColor\"/><rect x=\"8\" y=\"2\" width=\"14\" height=\"14\" rx=\"2\"/>",
"folder": "<path d=\"M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z\"/>",
"folder-tree": "<path d=\"M20 10a1 1 0 0 0 1-1V6a1 1 0 0 0-1-1h-2.5a1 1 0 0 1-.8-.4l-.9-1.2A1 1 0 0 0 15 3h-2a1 1 0 0 0-1 1v5a1 1 0 0 0 1 1Z\"/><path d=\"M20 21a1 1 0 0 0 1-1v-3a1 1 0 0 0-1-1h-2.9a1 1 0 0 1-.88-.55l-.42-.85a1 1 0 0 0-.92-.6H13a1 1 0 0 0-1 1v5a1 1 0 0 0 1 1Z\"/><path d=\"M3 5a2 2 0 0 0 2 2h3\"/><path d=\"M3 3v13a2 2 0 0 0 2 2h3\"/>",
"braces": "<path d=\"M8 3H7a2 2 0 0 0-2 2v5a2 2 0 0 1-2 2 2 2 0 0 1 2 2v5c0 1.1.9 2 2 2h1\"/><path d=\"M16 21h1a2 2 0 0 0 2-2v-5c0-1.1.9-2 2-2a2 2 0 0 1-2-2V5a2 2 0 0 0-2-2h-1\"/>",
"file": "<path d=\"M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z\"/><path d=\"M14 2v5a1 1 0 0 0 1 1h5\"/>",
"link-2-off": "<path d=\"M9 17H7A5 5 0 0 1 7 7\"/><path d=\"M15 7h2a5 5 0 0 1 4 8\"/><line x1=\"8\" x2=\"12\" y1=\"12\" y2=\"12\"/><line x1=\"2\" x2=\"22\" y1=\"2\" y2=\"22\"/>",
"layers": "<path d=\"M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z\"/><path d=\"M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12\"/><path d=\"M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17\"/>",
"eye-off": "<path d=\"M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.8 10.8 0 0 1-1.444 2.49\"/><path d=\"M14.084 14.158a3 3 0 0 1-4.242-4.242\"/><path d=\"M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143\"/><path d=\"m2 2 20 20\"/>",
"cookie": "<path d=\"M11 17h.01\"/><path d=\"M11.496 2c.324-.016.558.292.529.615a4 4 0 0 0 4.235 4.368.713.713 0 0 1 .758.757 4 4 0 0 0 4.366 4.237c.323-.03.63.204.614.527a10 10 0 0 1-2.915 6.566A1 1 0 1 1 4.93 4.918 10 10 0 0 1 11.496 2\"/><path d=\"M12 12h.01\"/><path d=\"M16 16h.01\"/><path d=\"M16 3h.01\"/><path d=\"M21 4h.01\"/><path d=\"M21 8h.01\"/><path d=\"M7 14h.01\"/><path d=\"M9 8h.01\"/>",
"server": "<rect width=\"20\" height=\"8\" x=\"2\" y=\"2\" rx=\"2\" ry=\"2\"/><rect width=\"20\" height=\"8\" x=\"2\" y=\"14\" rx=\"2\" ry=\"2\"/><line x1=\"6\" x2=\"6.01\" y1=\"6\" y2=\"6\"/><line x1=\"6\" x2=\"6.01\" y1=\"18\" y2=\"18\"/>",
"shield-check": "<path d=\"M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z\"/><path d=\"m9 12 2 2 4-4\"/>",
"route": "<path d=\"M9 5h8.5a1 1 0 0 1 0 7h-11a1 1 0 0 0 0 7H15\"/><circle cx=\"18\" cy=\"19\" r=\"3\"/><circle cx=\"6\" cy=\"5\" r=\"3\"/>",
"terminal": "<path d=\"M12 19h8\"/><path d=\"m4 17 6-6-6-6\"/>",
"chevron-left": "<path d=\"m15 18-6-6 6-6\"/>",
"copy": "<rect width=\"14\" height=\"14\" x=\"8\" y=\"8\" rx=\"2\" ry=\"2\"/><path d=\"M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2\"/>",
"ban": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"M4.929 4.929 19.07 19.071\"/>",
"text": "<path d=\"M21 5H3\"/><path d=\"M15 12H3\"/><path d=\"M17 19H3\"/>",
"eye": "<path d=\"M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/>",
"chevrons-down-up": "<path d=\"m7 20 5-5 5 5\"/><path d=\"m7 4 5 5 5-5\"/>",
"archive": "<rect width=\"20\" height=\"5\" x=\"2\" y=\"3\" rx=\"1\"/><path d=\"M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8\"/><path d=\"M10 12h4\"/>",
"smartphone": "<rect x=\"6\" y=\"2\" width=\"12\" height=\"20\" rx=\"2\" ry=\"2\"/><path d=\"M12 18h.01\"/>",
"workflow": "<rect width=\"8\" height=\"8\" x=\"3\" y=\"3\" rx=\"2\"/><path d=\"M7 11v4a2 2 0 0 0 2 2h4\"/><rect width=\"8\" height=\"8\" x=\"13\" y=\"13\" rx=\"2\"/>",
"book": "<path d=\"M12 7v14\"/><path d=\"M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z\"/>",
"database": "<ellipse cx=\"12\" cy=\"5\" rx=\"9\" ry=\"3\"/><path d=\"M3 5V19A9 3 0 0 0 21 19V5\"/><path d=\"M3 12A9 3 0 0 0 21 12\"/>",
"monitor": "<rect width=\"20\" height=\"14\" x=\"2\" y=\"3\" rx=\"2\"/><path d=\"M8 21h8\"/><path d=\"M12 17v4\"/>",
"x": "<path d=\"M18 6 6 18\"/><path d=\"m6 6 12 12\"/>"
};
const icon = k => { const s = document.createElement('span'); s.className = 'ic'; s.setAttribute('aria-hidden', 'true'); s.innerHTML = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[k] || ''}</svg>`; return s; };
const MENU = () => [
  [null, [['', 'Home', 'house'], ['automate', 'Automate', 'zap']]],
  ['Records', [['tickets', 'Complaints', 'ticket'], ['cases', 'Cases', 'folder-open']]],
  ['Investigation', [['network', 'Network', 'network', S.linked + S.mirrors], ['flagged', 'Flagged', 'flag', S.flagged], ['monitor', 'Monitoring', 'radar', S.alerts], ['intel', 'Blacklists', 'shield-ban']]],
  ['Settings', SETTINGS().map(([k, t]) => [k, t, {connect: 'plug', model: 'cpu', setup: 'download', users: 'users', office: 'building-2'}[k] || 'settings'])],
  ['Developer settings', DEVELOPER().map(([k, t]) => [k, t, {confidence: 'gauge', retries: 'refresh-cw', rules: 'list-checks', learning: 'graduation-cap'}[k]])]];
const keepUi = (k, v) => { try { return v === undefined ? localStorage.getItem(k) : localStorage.setItem(k, v); } catch { return null; } };

function sideMenu(at) {
  const link = ([k, t, i, n]) => h('a', {href: '#/' + k, title: t, class: at === k ? 'on' : '', 'aria-current': at === k ? 'page' : null}, icon(i), h('span', {}, t), n ? h('b', {}, n) : null);
  put($('#nav'), MENU().map(([t, l]) => {
    if (!t || !t.includes('ettings')) return h('section', {}, t ? h('h2', {}, t) : null, l.map(link));
    const open = l.some(([k]) => k === at) || keepUi(t) === '1';
    const d = h('details', {class: 'more', open}, h('summary', {title: t}, icon(t === 'Settings' ? 'settings' : 'file-code'), h('span', {}, t), icon('chevron-right')), l.map(link));
    d.addEventListener('toggle', () => { if (!l.some(([k]) => k === at)) keepUi(t, d.open ? '1' : '0'); });
    return h('section', {}, d);
  }));
  const u = S.user;
  put($('#where'), h('span', {}, 'Tamil Nadu Police'), h('b', {}, 'Cyber Crime Wing'));
  put($('#low'), h('a', {href: '#/about', title: 'About', class: at === 'about' ? 'on' : ''}, icon('info'), h('span', {}, 'About')), h('a', {href: 'manual.pdf', target: '_blank', rel: 'noopener', title: 'Manual'}, icon('book'), h('span', {}, 'Manual')));
  put($('#me'), h('details', {class: 'who'}, h('summary', {title: u.name, 'aria-label': 'Profile of ' + u.name}, h('img', {src: 'tn-emblem.png', alt: '', width: 30, height: 33})),
    h('div', {class: 'pop'}, h('div', {class: 'popwho'}, h('b', {}, u.name), h('small', {}, u.title || {admin: 'Administrator', analyst: 'Analyst', viewer: 'Viewer'}[u.role] || u.role)), h('a', {href: '#/password'}, icon('key-round'), 'Change password'), h('a', {href: '#/credits'}, icon('info'), 'Credits'), h('button', {type: 'button', onclick: act(async () => { await api('logout', 'POST', {}); keepUi('pwnote', ''); TOKEN.set(''); render(); })}, icon('log-out'), 'Sign out'))));
}
/* light or dark: kept in this browser. The sign-in page stays as it is. */
const dark = () => document.documentElement.dataset.theme === 'dark';
function paintTheme() {
  const want = keepUi('theme') === 'dark' && !document.body.classList.contains('out');
  document.documentElement.dataset.theme = want ? 'dark' : 'light';
  const b = $('#theme'), t = want ? 'Light mode' : 'Dark mode'; b.title = t; b.setAttribute('aria-label', t); put(b, icon(want ? 'sun' : 'moon'));
}
$('#theme').addEventListener('click', () => { keepUi('theme', dark() ? 'light' : 'dark'); paintTheme(); if ($('#app .chart, #app canvas')) render(); });
const phone = () => matchMedia('(max-width:1100px)').matches;
/* On a phone the menu slides in. On a wide screen it becomes a narrow strip of icons. */
const menu = open => { document.body.classList.toggle('sheet', !!open && phone()); $('#menu').setAttribute('aria-expanded', String(phone() ? !!open : !document.body.classList.contains('slim'))); };
if (keepUi('slim') === '1') document.body.classList.add('slim');
$('#menu').append(icon('panel-left'));
$('#menu').addEventListener('click', () => { if (phone()) return menu(!document.body.classList.contains('sheet')); keepUi('slim', document.body.classList.toggle('slim') ? '1' : '0'); menu(false); });
$('#shade').addEventListener('click', () => menu(false));
document.addEventListener('click', e => { if (e.target.closest('#side a')) menu(false); const w = $('#me details'); if (w && w.open && !e.target.closest('#me summary')) w.open = false; });

/* ---- search: pages, cases, complaints, or a new website ---- */
(() => {
  const q = $('#find'), out = $('#hits'); let known = null, on = 0;
  $('#findicon').append(icon('search'));
  const shut = () => { out.hidden = true; q.setAttribute('aria-expanded', 'false'); };
  const draw = async () => {
    const w = q.value.trim().toLowerCase(); if (!w || !S) return shut();
    known = known || Promise.all([api('cases'), api('complaints')]).then(([c, t]) => [...c.map(x => ['Case', x.title, '#/case/' + x.id]), ...t.rows.map(x => ['Complaint', `${x.ticket || x.ref} ${x.category || ''}`, `#/case/${x.case_id}/complaints/${x.id}`])]);
    let l; try { l = await known; } catch { known = null; return; }
    if (w !== q.value.trim().toLowerCase()) return;
    const hit = [...MENU().flatMap(([, x]) => x).map(([k, t]) => ['Page', t, '#/' + k]), ...l].filter(x => x[1].toLowerCase().includes(w)).slice(0, 9);
    if (/^(https?:\/\/)?[^\s/]+\.[a-z]{2,}(\/\S*)?$/i.test(w) && can('analyst')) hit.unshift(['Check', q.value.trim(), null]);
    on = 0; out.hidden = false; q.setAttribute('aria-expanded', 'true');
    put(out, hit.length ? hit.map(([k, t, to], i) => h('button', {type: 'button', role: 'option', 'aria-selected': String(!i), onclick: act(async () => { shut(); q.value = ''; if (!to) keepUi('typed', t); if (!to && location.hash === '#/automate/website') render(); location.hash = to || '#/automate/website'; })}, h('small', {}, k), h('span', {}, t))) : h('p', {class: 'empty'}, 'No match'));
  };
  q.addEventListener('input', draw); q.addEventListener('focus', () => { known = null; draw(); });
  q.addEventListener('keydown', e => { const l = [...out.querySelectorAll('button')]; if (e.key === 'Escape') { shut(); q.blur(); } if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); on = (on + (e.key === 'ArrowDown' ? 1 : -1) + l.length) % (l.length || 1); l.forEach((b, i) => b.setAttribute('aria-selected', String(i === on))); } if (e.key === 'Enter' && l[on] && !out.hidden) { e.preventDefault(); l[on].click(); } });
  document.addEventListener('click', e => { if (!e.target.closest('.seek')) shut(); });
  document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); q.focus(); q.select(); } if (e.key === 'Escape') { menu(false); shut(); } });
})();

/* ---- a table whose rows open to their full width ---- */
function openTable(head, list, cells, inside, empty) {
  if (!list.length) return h('p', {class: 'empty'}, empty);
  const t = table(['', ...head], list.map(x => ['', ...cells(x)]), empty), n = head.length + 1;
  t.classList.add('opens');
  [...t.querySelectorAll('tbody tr')].forEach((tr, i) => {
    const b = h('button', {type: 'button', class: 'plus', 'aria-expanded': 'false', 'aria-label': 'Show details'}, icon('chevron-right'));
    [...tr.cells].forEach((c, k) => { if (k > 1) c.dataset.l = head[k - 1]; });
    let row = null;
    const flip = () => {
      const on = b.getAttribute('aria-expanded') !== 'true';
      b.setAttribute('aria-expanded', String(on)); tr.classList.toggle('open', on);
      if (!on) { row.hidden = true; return; }
      if (row) { row.hidden = false; return; }
      const box = h('div', {class: 'inrow'}, h('p', {class: 'empty'}, 'Loading'));
      row = h('tr', {class: 'below'}, h('td', {colspan: String(n)}, box)); tr.after(row);
      Promise.resolve(inside(list[i])).then(x => put(box, x)).catch(e => put(box, h('p', {class: 'empty'}, e.message)));
    };
    b.addEventListener('click', flip); put(tr.firstChild, b);
    tr.addEventListener('click', e => { if (!e.target.closest('a,button,input,select,label') && !String(getSelection())) flip(); });
  });
  return t;
}
const facts = (l, cls) => h('dl', {class: 'pairs ' + (cls || '')}, l.filter(([, v]) => v != null && v !== '').map(([k, v]) => h('div', {}, h('dt', {}, k), h('dd', {}, v))));
/* a short list with a thin line for the amount */
const meters = (l, to) => { const top = Math.max(1, ...l.map(x => x[1])); return h('ul', {class: 'meters'}, l.map(([t, n, c]) => { const i = h('i', {}); i.style.width = 100 * n / top + '%'; if (c) i.style.background = c; return h('li', {}, h('span', {}, t), h('b', {}, n), h('div', {}, i)); })); };

/* ---- keyboard: J and K move through rows, Enter or Space opens one, / searches; going back returns to the same place ---- */
(() => {
  const at = new Map(); let here = location.hash, back = null;
  document.addEventListener('keydown', e => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest('input,textarea,select,dialog,[contenteditable]') || document.body.classList.contains('out')) return;
    if (e.key === '/') { e.preventDefault(); const q = $('#app input[type=search]') || $('#find'); q.focus(); q.select(); return; }
    const step = {j: 1, k: -1}[e.key.toLowerCase()]; if (!step) return;
    const l = [...document.querySelectorAll('#app tbody tr:not(.below)')].filter(r => r.offsetParent && r.querySelector('a,button')); if (!l.length) return;
    const now = l.indexOf(document.activeElement.closest('tr')), r = l[Math.max(0, Math.min(l.length - 1, now < 0 ? 0 : now + step))];
    e.preventDefault(); r.querySelector('.plus,a,button').focus(); r.scrollIntoView({block: 'nearest'});
  });
  addEventListener('scroll', () => { if (here === location.hash) at.set(here, scrollY); }, {passive: true});
  addEventListener('popstate', () => { back = at.get(location.hash) || 0; });
  addEventListener('hashchange', () => { here = null; const now = location.hash, y = back, end = Date.now() + 1500; back = null;
    const go = () => { if (location.hash !== now) return; if (!y || document.documentElement.scrollHeight >= y + innerHeight || Date.now() > end) { if (y) scrollTo(0, y); here = now; } else setTimeout(go, 60); }; setTimeout(go, 60); });
})();

async function passwordView() {
  put($('#app'), h('h1', {}, 'Change password'), h('section', {class: 'card slimcard'}, form(async (d, f) => { if (d.new !== d.again) throw new Error('The two new passwords are different.'); await api('password', 'POST', {old: d.old, new: d.new}); f.reset(); toast('Password changed'); location.hash = '#/'; },
    field('Present password', h('input', {name: 'old', type: 'password', required: true, autocomplete: 'current-password'})), field('New password', h('input', {name: 'new', type: 'password', required: true, minlength: '9', autocomplete: 'new-password'}), '(9 characters or more)'), field('New password again', h('input', {name: 'again', type: 'password', required: true, autocomplete: 'new-password'})), h('button', {}, 'Change'))));
}
