#!/usr/bin/env python3
"""Build a public-resource catalog from CPL's official Data & Funding directory.

This imports public page metadata and links only; it does not download datasets or access
restricted/sensitive underlying administrative records.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / 'public'
ORIGIN = 'https://courtfiles-sgt4y8hc.manus.space'
HUB = 'https://capolicylab.org/data-resources/'

RESOURCES = [
    {'title':'University of California Consumer Credit Panel','category':'Datasets for application','url':'https://capolicylab.org/data-resources/university-of-california-consumer-credit-panel/','fallback':'A consumer credit data resource offered by California Policy Lab for research applications.'},
    {'title':'Homelessness Research Accelerator','category':'Datasets for application','url':'https://capolicylab.org/policy-areas/homelessness-research-accelerator/','fallback':'A California Policy Lab initiative connecting homelessness research with data resources.'},
    {'title':'The Health Data Access Initiative (HDAI)','category':'Datasets for application','url':'https://capolicylab.org/data-resources/the-health-data-access-initiative-hdai/','fallback':'An initiative focused on access to health data for research and policy analysis.'},
    {'title':'Life Course Dataset','category':'Datasets for application','url':'https://capolicylab.org/data-resources/perli/life-course-dataset/','fallback':'A longitudinal research dataset listed by CPL under its Policy Evaluation and Research Linkage Initiative.'},
    {'title':'Safety Net Dataset','category':'Datasets for application','url':'https://capolicylab.org/data-resources/perli/safety-net-dataset/','fallback':'A safety-net research dataset listed by CPL under its Policy Evaluation and Research Linkage Initiative.'},
    {'title':'Los Angeles Prosecution Data Hub','category':'Datasets for application','url':'https://capolicylab.org/data-resources/los-angeles-prosecution-data-hub/','fallback':'A data hub focused on Los Angeles prosecution data and related research.'},
    {'title':'Student Supports Dataset','category':'Datasets for application','url':'https://capolicylab.org/topics/education/student-supports-the-role-of-social-safety-net-programs-in-college-student-success/','fallback':'A resource on student supports and the role of social safety-net programs in college success.'},
    {'title':'Policy Evaluation and Research Linkage Initiative (PERLI)','category':'Datasets for application','url':'https://capolicylab.org/data-resources/perli/','fallback':'CPL initiative linking administrative data for policy evaluation and research.'},
    {'title':'California’s Prison Population Dashboards','category':'Data dashboards','url':'https://capolicylab.org/californias-prison-population-dashboards/','fallback':'Interactive dashboards with information on California’s prison population.'},
    {'title':'California Credit Dashboard','category':'Data dashboards','url':'https://capolicylab.org/california-credit-dashboard/','fallback':'A dashboard presenting California consumer credit indicators.'},
    {'title':'College CalFresh Participation','category':'Data dashboards','url':'https://capolicylab.org/topics/education/student-supports-the-role-of-social-safety-net-programs-in-college-student-success/','fallback':'A resource on CalFresh participation and student supports in college.'},
    {'title':'California Crime Data','category':'Data dashboards','url':'https://capolicylab.org/california-crime-data/','fallback':'California crime data dashboards and related research resources.'},
    {'title':'Prop 36 (2024) Monthly Analysis','category':'Data dashboards','url':'https://capolicylab.org/prop-36/','fallback':'Monthly analysis of California Proposition 36 (2024) and related data.'},
    {'title':'Seed Grants','category':'Funding opportunities','url':'https://capolicylab.org/data-resources/cpl-seed-grants/','fallback':'California Policy Lab seed-grant information for researchers.'},
    {'title':'Graduate Fellowship Grants','category':'Funding opportunities','url':'https://capolicylab.org/data-resources/cpl-graduate-fellowship-grants/','fallback':'California Policy Lab graduate-fellowship grant information.'},
    {'title':'CPL Roadmap to government administrative data in California','category':'State administrative data','url':'https://capolicylab.org/california-data-roadmap/','fallback':'A roadmap to California state administrative data resources.'},
    {'title':'California Open Data Portal','category':'State administrative data','url':'https://data.ca.gov/','fallback':'California’s official open-data portal, linked by CPL as a state data resource.'},
    {'title':'Linking Administrative Data (white paper)','category':'Data linking resources','url':'https://capolicylab.org/data-resources/linking-administrative-data/','fallback':'A CPL white paper about linking government administrative data.'},
    {'title':'Connecting Families to Benefits Using Linked Data: a Toolkit','category':'Data linking resources','url':'https://capolicylab.org/connecting-families-to-benefits-using-linked-data-a-toolkit/','fallback':'A toolkit on using linked data to connect families with public benefits.'},
    {'title':'CPL Hosted Projects','category':'CPL hosted projects','url':'https://capolicylab.org/cpl-hosted-projects/','fallback':'Information about CPL’s Secure Data Hub, hosting services, costs, and current hosted projects.'},
]

ACCESS_NOTES = {
    'Datasets for application':'CPL lists this as a research data resource. Check the official page for eligibility and application requirements; the underlying data are not copied here.',
    'Data dashboards':'This is a public-facing dashboard or analysis page. Use its official page for current charts, definitions, and any download options.',
    'Funding opportunities':'Program information for researchers; this is not a dataset download.',
    'State administrative data':'A directory or external portal for administrative data. Availability, terms, and access restrictions vary by dataset and agency.',
    'Data linking resources':'Guidance or reference material about data linkage; not a raw-data download.',
    'CPL hosted projects':'Information about secure data hosting and hosted projects. This catalog does not expose project-level or sensitive records.',
}

class MetadataParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta = {}
        self.title_parts = []
        self.in_title = False
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag.lower() == 'meta':
            key = (attrs.get('name') or attrs.get('property') or '').lower()
            val = attrs.get('content')
            if key and val:
                self.meta[key] = val.strip()
        elif tag.lower() == 'title':
            self.in_title = True
    def handle_endtag(self, tag):
        if tag.lower() == 'title':
            self.in_title = False
    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data.strip())


def fetch_summary(resource):
    req = urllib.request.Request(resource['url'], headers={'User-Agent':'Mozilla/5.0 (compatible; public-resource-catalog/1.0)'})
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            raw = response.read(1_500_000)
        parser = MetadataParser()
        parser.feed(raw.decode('utf-8', errors='replace'))
        summary = parser.meta.get('description') or parser.meta.get('og:description') or parser.meta.get('twitter:description')
        title = parser.meta.get('og:title') or ' '.join(parser.title_parts)
        summary = re.sub(r'\s+', ' ', summary or '').strip()
        return summary[:600], title[:300], ''
    except Exception as exc:
        return '', '', f'{type(exc).__name__}: {exc}'


def e(s):
    return escape(str(s), quote=True)

# Retrieve the same public metadata field from each official resource page using bounded concurrency.
with ThreadPoolExecutor(max_workers=6) as pool:
    futures = {pool.submit(fetch_summary, r): i for i, r in enumerate(RESOURCES)}
    for future in as_completed(futures):
        i = futures[future]
        summary, page_title, error = future.result()
        RESOURCES[i]['summary'] = summary or RESOURCES[i]['fallback']
        RESOURCES[i]['page_title'] = page_title
        RESOURCES[i]['metadata_fetch_note'] = error
        RESOURCES[i]['access_note'] = ACCESS_NOTES[RESOURCES[i]['category']]
        RESOURCES[i]['catalog_url'] = ORIGIN + '/cal-policy-lab-resources.html'

# Save machine-readable catalog.
catalog = {
    'title':'California Policy Lab public data and resources',
    'source_page':HUB,
    'site_page':ORIGIN + '/cal-policy-lab-resources.html',
    'scope_note':'This is a directory of public descriptions, dashboards, application resources, and links. It does not contain restricted or sensitive administrative records.',
    'resource_count':len(RESOURCES),
    'resources':RESOURCES,
}
(PUBLIC / 'cpl-resources.json').write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding='utf-8')

# Render crawler-readable cards directly into the initial HTML response.
items_html=[]
for r in RESOURCES:
    terms=' '.join([r['title'],r['category'],r['summary']]).lower()
    items_html.append(
        f'<article class="cpl-resource" data-search="{e(terms)}">'
        f'<p class="resource-category">{e(r["category"])}</p>'
        f'<h2><a href="{e(r["url"])}" target="_blank" rel="noopener">{e(r["title"])}</a></h2>'
        f'<p>{e(r["summary"])}</p>'
        f'<p class="resource-access"><strong>Access note:</strong> {e(r["access_note"])}</p>'
        f'<p><a href="{e(r["url"])}" target="_blank" rel="noopener">Open official resource</a></p>'
        '</article>'
    )
jsonld={'@context':'https://schema.org','@type':'CollectionPage','name':'California Policy Lab public data and resources','url':ORIGIN+'/cal-policy-lab-resources.html','description':catalog['scope_note'],'mainEntity':{'@type':'ItemList','numberOfItems':len(RESOURCES),'itemListElement':[{'@type':'ListItem','position':i+1,'item':{'@type':'CreativeWork','name':r['title'],'url':r['url'],'description':r['summary']}} for i,r in enumerate(RESOURCES)]}}
jsonld_text=json.dumps(jsonld,ensure_ascii=False).replace('</','<\\/')
page=f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cal Policy Lab Resources | California Courts Report Library</title>
<meta name="description" content="A searchable catalog of California Policy Lab public datasets, dashboards, funding information, and data-linking resources.">
<meta name="keywords" content="California Policy Lab, public data resources, California dashboards, administrative data, data linking">
<meta property="og:type" content="website">
<meta property="og:site_name" content="California Courts Report Library">
<meta property="og:title" content="Cal Policy Lab Resources">
<meta property="og:description" content="A searchable catalog of California Policy Lab public datasets, dashboards, funding information, and data-linking resources.">
<meta property="og:url" content="{ORIGIN}/cal-policy-lab-resources.html">
<meta property="og:image" content="{ORIGIN}/report-library-card.png">
<meta name="twitter:card" content="summary">
<meta name="twitter:title" content="Cal Policy Lab Resources">
<meta name="twitter:description" content="A searchable catalog of California Policy Lab public resources.">
<meta name="twitter:image" content="{ORIGIN}/report-library-card.png">
<link rel="canonical" href="{ORIGIN}/cal-policy-lab-resources.html">
<link rel="stylesheet" href="/styles.css">
<script type="application/ld+json">{jsonld_text}</script>
</head>
<body>
<header class="site-header"><a class="brand" href="/">California Courts Report Library</a><nav class="top-nav"><a href="/">Report library</a><a href="/cal-policy-lab-resources.html" aria-current="page">Cal Policy Lab resources</a><a href="/llms.txt">AI-readable index</a></nav></header>
<main class="home cpl-page">
<nav aria-label="Breadcrumb"><a href="/">Report library</a> <span aria-hidden="true">/</span> Cal Policy Lab resources</nav>
<h1>Cal Policy Lab public resources</h1>
<p class="intro">A searchable directory of the public resources listed by the California Policy Lab, including research datasets, dashboards, grant information, administrative-data links, and data-linking guidance.</p>
<p class="access-caveat">CPL notes that some underlying administrative data are sensitive or granular and are managed with privacy safeguards. This catalog contains public descriptions and official links only—not restricted records or copies of the underlying datasets. Access conditions vary by resource.</p>
<p class="source-note">Source: <a href="{HUB}" target="_blank" rel="noopener">CPL Data and funding</a> · {len(RESOURCES)} public-resource entries</p>
<div class="searchbar"><label for="cpl-search">Search CPL resources</label><input id="cpl-search" type="search" placeholder="Search title, category, or description…" autocomplete="off"><span id="cpl-result-count" aria-live="polite">{len(RESOURCES)} resources</span></div>
<p class="machine-links"><a href="/cpl-resources.json">Machine-readable JSON catalog</a><a href="/llms.txt">AI-readable index</a></p>
<section class="cpl-resource-list" aria-label="California Policy Lab resources">{''.join(items_html)}</section>
</main>
<footer><p>Descriptions are drawn from public California Policy Lab page metadata where available. Follow the official links for current information and access terms.</p></footer>
<script src="/app.js" defer></script>
</body>
</html>'''
(PUBLIC / 'cal-policy-lab-resources.html').write_text(page, encoding='utf-8')

# Update home navigation without replacing the existing static report list.
home_path=PUBLIC/'index.html'
home=home_path.read_text(encoding='utf-8')
old='<header class="site-header"><a class="brand" href="/">California Courts Report Library</a><a href="/llms.txt">AI-readable index</a></header>'
new='<header class="site-header"><a class="brand" href="/">California Courts Report Library</a><nav class="top-nav"><a href="/">Report library</a><a href="/cal-policy-lab-resources.html">Cal Policy Lab resources</a><a href="/llms.txt">AI-readable index</a></nav></header>'
if old not in home:
    raise RuntimeError('Expected home header not found; refusing to replace an unknown layout.')
home_path.write_text(home.replace(old,new),encoding='utf-8')

# Extend browser-side search with an independent CPL-resource filter.
(PUBLIC/'app.js').write_text('''(() => {
  const normalize = (value) => value.normalize('NFKD').toLocaleLowerCase().trim();
  function attachSearch(inputId, rowSelector, counterId, noun) {
    const input = document.getElementById(inputId);
    const rows = Array.from(document.querySelectorAll(rowSelector));
    const counter = document.getElementById(counterId);
    if (!input || !counter) return;
    input.addEventListener('input', () => {
      const query = normalize(input.value);
      let shown = 0;
      for (const row of rows) {
        const match = !query || normalize(row.dataset.search || '').includes(query);
        row.hidden = !match;
        if (match) shown++;
      }
      counter.textContent = `${shown} ${shown === 1 ? noun : noun + 's'}`;
    });
  }
  attachSearch('report-search', '.report-row', 'result-count', 'report');
  attachSearch('cpl-search', '.cpl-resource', 'cpl-result-count', 'resource');
})();
''',encoding='utf-8')

css_path=PUBLIC/'styles.css'
css=css_path.read_text(encoding='utf-8')
css += '''\n.top-nav { display:flex; gap:1rem; align-items:center; flex-wrap:wrap; }\n.top-nav a { font-size:.9rem; }\n.cpl-page > nav { margin-bottom:1rem; color:var(--muted); font-size:.9rem; }\n.access-caveat { padding:1rem; border-left:4px solid var(--blue); background:var(--accent); color:var(--ink); }\n.cpl-resource-list { display:grid; grid-template-columns:1fr; gap:0; }\n.cpl-resource { padding:1.15rem 0; border-bottom:1px solid var(--border); }\n.cpl-resource[hidden] { display:none; }\n.cpl-resource h2 { margin:.15rem 0 .4rem; font-size:1.12rem; }\n.cpl-resource p { margin:.45rem 0; }\n.resource-category { color:var(--muted); font-size:.82rem; font-weight:700; text-transform:uppercase; letter-spacing:.045em; }\n.resource-access { color:var(--muted); font-size:.92rem; }\n@media (max-width:680px) { .site-header { align-items:flex-start; padding-top:.7rem; padding-bottom:.7rem; flex-wrap:wrap; } .top-nav { gap:.55rem .9rem; } }\n'''
css_path.write_text(css,encoding='utf-8')

# Keep route discovery and the sitemap aligned with exact static URLs.
routes_path=PUBLIC/'manus-routes.json'
routes=json.loads(routes_path.read_text(encoding='utf-8'))['routes']
resource_route={'path':'/cal-policy-lab-resources.html','title':'Cal Policy Lab public resources'}
routes=[r for r in routes if r.get('path') != resource_route['path']]
routes.append(resource_route)
routes_path.write_text(json.dumps({'routes':routes},ensure_ascii=False,indent=2),encoding='utf-8')

sitemap_path=PUBLIC/'sitemap.xml'
tree=ET.parse(sitemap_path)
root=tree.getroot()
ns='{http://www.sitemaps.org/schemas/sitemap/0.9}'
resource_url=ORIGIN+resource_route['path']
if not any((el.find(ns+'loc').text if el.find(ns+'loc') is not None else '')==resource_url for el in root.findall(ns+'url')):
    url_node=ET.SubElement(root,ns+'url')
    ET.SubElement(url_node,ns+'loc').text=resource_url
ET.register_namespace('', 'http://www.sitemaps.org/schemas/sitemap/0.9')
tree.write(sitemap_path,encoding='utf-8',xml_declaration=True)

llms_path=PUBLIC/'llms.txt'
llms=llms_path.read_text(encoding='utf-8')
marker='## Cal Policy Lab resources'
if marker in llms:
    llms=llms.split(marker)[0].rstrip()+'\n'
llms += f'\n{marker}\n\n- [Searchable Cal Policy Lab public-resource catalog]({resource_url})\n- [CPL resource metadata JSON]({ORIGIN}/cpl-resources.json)\n- [Official CPL Data and funding page]({HUB})\n\n'
for r in RESOURCES:
    llms += f'- [{r["title"]}]({r["url"]}) — {r["category"]}; catalog record: {resource_url}\n'
llms_path.write_text(llms,encoding='utf-8')

print(f'Built {len(RESOURCES)} resource records; catalog at {PUBLIC}/cal-policy-lab-resources.html')
print('Metadata descriptions obtained:',sum(1 for r in RESOURCES if r['page_title'] or not r['metadata_fetch_note']))
