"""Fictional demo assets (all data synthetic) and end-to-end runner for slides-template."""
from pathlib import Path
import st_core as C
import st_build as B
import slides_template as S

SAMPLE_PAPER = '''# Moisture-Stable Layered Perovskite Solar Cells (FICTIONAL SAMPLE)

> FICTIONAL SAMPLE: all numbers, devices and results in this document are synthetic and exist only to test the slides-template skill.

## Abstract
We report a fictional layered perovskite absorber that reaches 21.4% power conversion efficiency and retains 92% of its initial output after 1000 h at 85 \u00b0C and 65% relative humidity.

## Introduction
Layered perovskites gain moisture resistance from organic spacers but often suffer from slow charge transport across the inorganic sheets. Our fictional design inserts a fluorinated spacer that shortens the interlayer distance to 1.42 nm and improves coupling between adjacent sheets.

## Results
### Moisture stability
Devices built with the fluorinated spacer kept 92% of their initial efficiency after 1000 h at 85 \u00b0C and 65% relative humidity. Unprotected control devices failed within 180 h under the same damp-heat aging.

### Efficiency and hysteresis
The champion fictional cell reached 21.4% efficiency with a hysteresis index of 0.03. Impedance spectra were recorded from 1 Hz to 1 MHz to separate transport and recombination contributions.

## Methods
All films were annealed at 100 \u00b0C for 10 min in a nitrogen glovebox before electrode deposition.

## Conclusion
The fictional spacer design combines 21.4% efficiency with 1000 h damp-heat stability, showing that shortened interlayer spacing is compatible with moisture resistance.
'''

SAMPLE_TEMPLATE = {
    'name': 'Lumen Academic 16:9 (fictional sample)',
    'slide_size': {'w': 13.333, 'h': 7.5},
    'theme': {'major_font': 'Lora', 'minor_font': 'Inter',
              'colors': {'dk1': '1C2430', 'lt1': 'FFFFFF', 'dk2': '4A5568', 'lt2': 'F2F5F9',
                         'accent1': '0F5C8C', 'accent2': 'C0504D', 'accent3': '2E7D5B', 'accent4': '8C6D1F',
                         'accent5': '5B4B8A', 'accent6': '3A6EA5', 'hlink': '1F6FB2', 'folHlink': '6B5FA8'}},
    'ladder': {'title': [40, 36, 32, 30, 28, 26, 24], 'claim': [24, 22, 20, 18, 16],
               'body': [24, 22, 20, 18, 16, 14, 12], 'caption': [14, 12, 10], 'table': [14, 12, 10],
               'min_body': 12, 'min_title': 24, 'min_ppi': 120, 'min_figure_height': 2.0,
               'margin': 0.55, 'gutter': 0.18, 'line_spacing': 1.18},
    'layouts': [
        {'name': 'Title Slide', 'type': 'title', 'placeholders': [
            {'type': 'ctrTitle', 'idx': '0', 'x': 0.85, 'y': 1.55, 'w': 11.63, 'h': 1.75},
            {'type': 'subTitle', 'idx': '0', 'x': 0.85, 'y': 3.45, 'w': 11.63, 'h': 0.85},
            {'type': 'ftr', 'idx': '0', 'x': 0.55, 'y': 7.08, 'w': 7.4, 'h': 0.3},
            {'type': 'sldNum', 'idx': '0', 'x': 11.78, 'y': 7.08, 'w': 1.0, 'h': 0.3}]},
        {'name': 'Section Header', 'type': 'section', 'placeholders': [
            {'type': 'title', 'idx': '0', 'x': 0.85, 'y': 2.35, 'w': 11.63, 'h': 1.25}]},
        {'name': 'Title and Content', 'type': 'content', 'placeholders': [
            {'type': 'title', 'idx': '0', 'x': 0.55, 'y': 0.32, 'w': 12.23, 'h': 0.98},
            {'type': 'body', 'idx': '1', 'x': 0.55, 'y': 1.48, 'w': 12.23, 'h': 5.05},
            {'type': 'ftr', 'idx': '0', 'x': 0.55, 'y': 7.08, 'w': 7.4, 'h': 0.3},
            {'type': 'sldNum', 'idx': '0', 'x': 11.78, 'y': 7.08, 'w': 1.0, 'h': 0.3}]},
        {'name': 'Two Content', 'type': 'two-col', 'placeholders': [
            {'type': 'title', 'idx': '0', 'x': 0.55, 'y': 0.32, 'w': 12.23, 'h': 0.98},
            {'type': 'body', 'idx': '1', 'x': 0.55, 'y': 1.48, 'w': 5.94, 'h': 5.05},
            {'type': 'body', 'idx': '2', 'x': 6.84, 'y': 1.48, 'w': 5.94, 'h': 5.05},
            {'type': 'ftr', 'idx': '0', 'x': 0.55, 'y': 7.08, 'w': 7.4, 'h': 0.3},
            {'type': 'sldNum', 'idx': '0', 'x': 11.78, 'y': 7.08, 'w': 1.0, 'h': 0.3}]},
        {'name': 'Title and Picture', 'type': 'figure', 'placeholders': [
            {'type': 'title', 'idx': '0', 'x': 0.55, 'y': 0.32, 'w': 12.23, 'h': 0.98},
            {'type': 'pic', 'idx': '1', 'x': 0.55, 'y': 1.48, 'w': 12.23, 'h': 5.05},
            {'type': 'ftr', 'idx': '0', 'x': 0.55, 'y': 7.08, 'w': 7.4, 'h': 0.3},
            {'type': 'sldNum', 'idx': '0', 'x': 11.78, 'y': 7.08, 'w': 1.0, 'h': 0.3}]},
        {'name': 'Closing', 'type': 'closing', 'placeholders': [
            {'type': 'ctrTitle', 'idx': '0', 'x': 0.85, 'y': 2.55, 'w': 11.63, 'h': 1.3}]}]}


def _deck():
    return {'title': 'Fictional layered perovskite demo deck', 'slides': [
        {'role': 'title', 'title': 'Moisture-Stable Layered Perovskite Solar Cells (Fictional Sample)',
         'subtitle': 'Synthetic demo deck for slides-template - all data fictional',
         'evidence': [{'locator': 'paper.md#sec-2', 'quote': 'We report a fictional layered perovskite absorber that reaches 21.4% power conversion efficiency and retains 92% of its initial output after 1000 h at 85 \u00b0C and 65% relative humidity.'}]},
        {'role': 'outline', 'title': 'Outline',
         'bullets': ['Introduction: fluorinated spacer design', 'Moisture stability under damp-heat stress',
                     'Efficiency and hysteresis', 'Methods and stability summary', 'Conclusion'],
         'evidence': [{'locator': 'paper.md#sec-3'}]},
        {'role': 'content', 'title': 'Introduction: fluorinated spacer design',
         'claim': 'A fluorinated spacer shortens the interlayer distance to 1.42 nm and keeps the lattice moisture-resistant.',
         'bullets': ['Layered perovskites gain moisture resistance from organic spacers but often suffer from slow charge transport across the inorganic sheets.',
                     'Our fictional design inserts a fluorinated spacer that shortens the interlayer distance to 1.42 nm.',
                     'Improved coupling between adjacent sheets is the main transport argument of this fictional study.'],
         'evidence': [{'locator': 'paper.md#sec-3', 'quote': 'Our fictional design inserts a fluorinated spacer that shortens the interlayer distance to 1.42 nm and improves coupling between adjacent sheets.'}]},
        {'role': 'content', 'title': 'Moisture stability under combined damp-heat and illumination stress',
         'claim': 'Devices with the fluorinated spacer retained 92% of their initial efficiency after 1000 h at 85 \u00b0C and 65% relative humidity, while unprotected controls failed within 180 h in this fictional aging test.',
         'bullets': ['Devices kept 92% of initial efficiency after 1000 h at 85 \u00b0C and 65% relative humidity.',
                     'Unprotected control devices failed within 180 h under the same damp-heat aging.',
                     'The fictional spacer remains hydrophobic after 1000 h, consistent with the impedance analysis.',
                     'No delamination was observed at 85 \u00b0C, suggesting mechanical robustness of the fictional stack.'],
         'evidence': [{'locator': 'paper.md#sec-5', 'quote': 'Devices built with the fluorinated spacer kept 92% of their initial efficiency after 1000 h at 85 \u00b0C and 65% relative humidity.'}]},
        {'role': 'figure',
         'title': 'Efficiency and stability overview across two fictional device batches: champion efficiency and damp-heat retention under combined stress',
         'claim': 'The champion fictional cell combines 21.4% efficiency with 92% retention after 1000 h at 85 \u00b0C and 65% relative humidity.',
         'figures': [
             {'path': 'figs/fig1_bars.png', 'label': 'Fig. 1', 'caption': 'Efficiency across fictional device batches', 'source': 'paper.md#sec-6'},
             {'path': 'figs/fig2_curve.png', 'label': 'Fig. 2', 'caption': 'Damp-heat retention over 1000 h', 'source': 'paper.md#sec-6'}],
         'bullets': ['Impedance spectra were recorded from 1 Hz to 1 MHz.',
                     'All films were annealed at 100 \u00b0C for 10 min in a nitrogen glovebox.'],
         'evidence': [{'locator': 'paper.md#sec-6', 'quote': 'The champion fictional cell reached 21.4% efficiency with a hysteresis index of 0.03.'}]},
        {'role': 'table', 'title': 'Methods and stability summary',
         'bullets': ['Table 1 summarizes the fictional methods and stability metrics from the source material.',
                     'Annealing: 100 \u00b0C for 10 min in a nitrogen glovebox.'],
         'table': {'label': 'Table 1', 'source': 'paper.md#sec-7',
                   'headers': ['Metric', 'Champion device', 'Control device', 'Fictional source'],
                   'rows': [['Efficiency', '21.4%', '17.9%', 'Abstract summary'],
                            ['Damp-heat aging at 85 \u00b0C and 65% relative humidity for 1000 h (fictional protocol)', '92% retention', 'Failed within 180 h', 'Moisture stability section'],
                            ['Annealing condition', '100 \u00b0C for 10 min', '100 \u00b0C for 10 min', 'Methods section']]},
         'evidence': [{'locator': 'paper.md#sec-7'}]},
        {'role': 'summary', 'title': 'Conclusion',
         'claim': 'The fictional fluorinated spacer combines 21.4% efficiency with 1000 h damp-heat stability.',
         'bullets': ['Fluorinated spacer shortens interlayer distance to 1.42 nm.',
                     '92% retention after 1000 h at 85 \u00b0C and 65% relative humidity.',
                     'Champion efficiency reaches 21.4% with a hysteresis index of 0.03.'],
         'evidence': [{'locator': 'paper.md#sec-8', 'quote': 'The fictional spacer design combines 21.4% efficiency with 1000 h damp-heat stability, showing that shortened interlayer spacing is compatible with moisture resistance.'}]}]}


def _case():
    return {'case_id': 'fictional-demo-slides-template-001',
            'title': 'Fictional layered perovskite deck adaptation',
            'template': 'sample_template.json', 'source_deck': 'sample_deck.json', 'paper': 'sample_paper.md',
            'footer_text': 'Fictional demo - slides-template',
            'constraints': {'min_body': 12, 'min_title': 24, 'min_ppi': 120, 'min_figure_height': 2.0, 'slide_count': 8},
            'output_contract': {'required_fields': ['case_id', 'status', 'deliverables', 'metrics', 'uncertainty', 'slide_count', 'deck', 'figures']}}


def run_demo(out):
    out = Path(out)
    assets = out / 'assets'
    figs = assets / 'figs'
    figs.mkdir(parents=True, exist_ok=True)
    (assets / 'sample_paper.md').write_text(SAMPLE_PAPER, encoding='utf8', newline='\n')
    C.save_json(assets / 'sample_deck.json', _deck())
    C.save_json(assets / 'sample_template.json', SAMPLE_TEMPLATE)
    C.save_json(assets / 'sample_case.json', _case())
    (figs / 'fig1_bars.png').write_bytes(B.make_png(960, 540, 'bars', 2))
    (figs / 'fig2_curve.png').write_bytes(B.make_png(520, 300, 'curve', 3))
    tpl = C.attach_ladder(C.normalize_template(SAMPLE_TEMPLATE), SAMPLE_TEMPLATE)
    B.build_template_pptx(tpl, assets / 'sample_template.pptx')
    res = S.execute(assets / 'sample_case.json', out / 'run')
    v = res.get('verification') or {}
    m = res.get('metrics') or {}
    nc = res.get('naive_comparison') or {}
    nv = nc.get('naive') or {}
    return {'demo': 'fictional sample assets; measured numbers are not official scoring data',
            'assets_dir': 'assets', 'run_dir': 'run', 'case_id': res.get('case_id'), 'status': res.get('status'),
            'slides': m.get('slides'), 'deck_bytes': (res.get('deck') or {}).get('bytes'),
            'deck_sha256': (res.get('deck') or {}).get('sha256'),
            'adapted': {k: m.get(k) for k in ('inherited_placeholders', 'overflow_boxes', 'below_floor', 'distorted_images',
                                              'low_ppi_images', 'small_images', 'footer_missing', 'slidenum_missing',
                                              'notes_missing', 'font_mismatch', 'shortened_texts', 'moved_to_notes')},
            'numbers': m.get('numbers'),
            'naive': {k: nv.get(k) for k in ('inherited_placeholders', 'overflow_boxes', 'below_floor', 'distorted_images',
                                             'low_ppi_images', 'small_images', 'footer_missing', 'notes_missing', 'font_mismatch')},
            'verification': {'passed': v.get('passed'), 'failed': v.get('failed'), 'all_pass': v.get('all_pass'),
                             'failed_checks': [c['id'] for c in v.get('checks', []) if not c['pass']]}}
