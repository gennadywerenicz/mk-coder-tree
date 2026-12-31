import sys
sys.path.insert(0, '.')
import main
from mktree.catalog import BRICKS

print('кирпичей в реестре:', len(BRICKS))
print('%-22s %-9s %-9s %-9s %-9s %-9s %-9s' % (
    'кирпич', 'контракт', 'sys .h', 'таблица', 'behavior', 'эталон', 'в App'))
for bid in sorted(BRICKS):
    state = {'title': 't', 'params': {},
             'bricks': {bid: {'approved': 0}, 'state_machine': {'approved': 0}}}
    files = main.system_model_files(state)
    row = [
        bid in main.CONTRACT_BRICKS,
        'App/%s.h' % bid in files,
        bool(main._repair_contract_lines({'brick': bid})),
        main._behavior_test_source('App/%s.c' % bid, files) is not None,
        'App/%s.c' % bid in main._reference_dependency_sources(files),
        ('"%s"' % bid) in open('main.py', encoding='utf-8').read().split(
            'def _app_file_prompt')[1].split('def _tests_file_prompt')[0],
    ]
    print('%-22s %s' % (bid, ' '.join('%-9s' % ('да' if x else 'НЕТ') for x in row)))
