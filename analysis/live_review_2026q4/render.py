"""5단계: report_template.html + out/report_data.json → out/report.html"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(HERE, 'report_template.html'), encoding='utf-8') as f:
    tpl = f.read()
with open(os.path.join(HERE, 'out', 'report_data.json'), encoding='utf-8') as f:
    data = f.read().replace('</', '<\\/')
comp_path = os.path.join(HERE, 'out', 'components_section.html')
comp = open(comp_path, encoding='utf-8').read() if os.path.exists(comp_path) else ''
with open(os.path.join(HERE, 'out', 'report.html'), 'w', encoding='utf-8') as f:
    f.write(tpl.replace('<!--__COMPONENTS__-->', comp).replace('/*__DATA__*/', data))
print('out/report.html written')
