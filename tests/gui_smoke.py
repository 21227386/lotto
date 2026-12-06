"""Real Tk integration check; requires a display. Uses synthetic data only."""
from pathlib import Path
import random
from datetime import datetime, timedelta
import tempfile
from unittest.mock import patch

from openpyxl import Workbook, load_workbook
from excel_io import HEADERS
from lotto_gui import App
from model import OUTPUT_COMPOSITION_PLAN as COMPOSITION_PLAN, OUTPUT_SUBCOMPOSITION_PLAN as SUBCOMPOSITION_PLAN, passes_pattern_rules, passes_ticket_row_rules, passes_ticket_grid_rules, balanced_recommendations, estimate, frequency_groups, frequency_subgroups


def classes(widget):
    return [widget.winfo_class()] + [name for child in widget.winfo_children() for name in classes(child)]


def run():
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / 'input.xlsx'
        output = Path(tmp) / 'output.xlsx'
        book = Workbook()
        book.active.append(HEADERS)
        rng = random.Random(43)
        for draw in range(836, 1249):
            book.active.append([draw, datetime(2018, 12, 8) + timedelta(weeks=draw - 836)] + rng.sample(range(1, 46), 6))
        book.save(source)
        book.close()
        app = App()
        errors = []
        try:
            app.update()
            with patch('lotto_gui.messagebox.showerror', side_effect=lambda *args: errors.append(args)):
                app.load_path(source)
                expected_groups = frequency_subgroups(estimate(app.data.draws))
                for name, variable, parent in zip(('고빈도', '중빈도', '저빈도'), app.group_vars, expected_groups):
                    assert variable.get() == name + ': ' + '  |  '.join(' '.join(f'{n:02d}' for n in part) for part in parent)
                lookup = {e.number: e.mean for e in estimate(app.data.draws)}
                expected_bold = {n for parent in expected_groups for part in parent for n in part
                                 if lookup[n] == max(lookup[k] for subgroup in parent for k in subgroup)}
                assert app.emphasized_numbers == expected_bold
                for parent, row in zip(expected_groups, app.group_number_labels):
                    numbers = [n for part in parent for n in part]
                    assert [label['text'] for label in row] == [f'{n:02d}' for n in numbers]
                    for number, label in zip(numbers, row):
                        assert str(label['foreground']) == ('#000000' if number in expected_bold else '#687585')
                        assert ('bold' in str(label['font'])) == (number in expected_bold)
                with patch('lotto_gui.balanced_recommendations', wraps=balanced_recommendations) as calculation:
                    app.analyze()
                    assert calculation.call_args.kwargs['use_historical_profiles'] is False
                    assert calculation.call_args.kwargs['previous_draw'] == app.data.draws[-1]
                app.update()
                assert app.revealing and app.machine.running
                assert app.revealed_count == 0
                assert all(label['text'] == '—' for row in app.number_labels for label in row)
                initial = list(app.recommendations)
                app.analyze()
                assert app.recommendations == initial and app.revealed_count == 0
                assert app.machine.winfo_rootx() > app.results_frame.winfo_rootx()
                assert app.machine.winfo_ismapped()
                for expected_count in range(1, 61):
                    app.after_cancel(app._reveal_timer)
                    app._reveal_timer = None
                    app.reveal_next()
                    assert app.revealed_count == expected_count
                    assert sum(label['text'] != '—' for row in app.number_labels for label in row) == expected_count
                app.finish_reveal()
                assert not app.revealing and not app.machine.running
                assert app.machine._timer is None and app._reveal_timer is None
                assert app.machine.last_number == app.recommendations[-1].numbers[-1]
                assert str(app.save_button['state']) == 'normal'
                assert app.title() == 'Lotto Generator'
                assert app.copyright_label['text'] == 'Hun-Kee, Lee All rights Reserved.'
                assert 'Times New Roman' in str(app.copyright_label['font'])
                assert app.copyright_label.winfo_ismapped()
                assert app.copyright_label.winfo_y() + app.copyright_label.winfo_height() <= app.winfo_height()
                assert app.select_button['text'] == 'Select Input File'
                assert 'Text' not in classes(app) and 'Treeview' not in classes(app)
                assert len(app.recommendations) == 10
                assert all(len(set(r.numbers) & set(app.data.draws[-1])) <= 2 for r in app.recommendations)
                assert len({r.numbers for r in app.recommendations}) == 10
                assert all(len(set(r.numbers)) == 6 and passes_ticket_grid_rules(r.numbers) for r in app.recommendations)
                groups = frequency_groups(estimate(app.data.draws))
                assert tuple(r.composition for r in app.recommendations) == COMPOSITION_PLAN
                assert tuple(r.subcomposition for r in app.recommendations) == SUBCOMPOSITION_PLAN
                assert all(tuple(tuple(len(set(r.numbers) & set(part)) for part in parent) for parent in expected_groups)
                           == r.subcomposition for r in app.recommendations)
                assert all(tuple(len(set(r.numbers) & set(group)) for group in groups) == r.composition
                           for r in app.recommendations)
                assert '1249' in app.status.get() and '413' in app.status.get()
                assert app.data.ids[0] == 836 and len(app.data.draws) == 413
                assert app.header_image.width() > 0 and app.banner.winfo_ismapped()
                first = list(app.recommendations)
                with patch('lotto_gui.balanced_recommendations', side_effect=RuntimeError('cached result should be reused')):
                    app.analyze()
                assert app.recommendations == first
                assert [[label['text'] for label in row] for row in app.number_labels] == [
                    [f'{n:02d}' for n in result.numbers] for result in first]
                with patch('lotto_gui.filedialog.asksaveasfilename', return_value=str(output)):
                    app.save()
                result = load_workbook(output)
                assert result['설정']['B2'].value == 1249
                assert result['설정']['B3'].value == 413
                assert result['추천번호'].max_row == 11
                assert {'구매 용지 행 제한', '구매 용지 열 제한'} <= {row[0] for row in result['설정'].values}
                settings = dict(result['설정'].values)
                assert '최대 2개' in settings['구매 용지 열 제한']
                assert '최대 2개' in settings['직전 회차 중복 제한']
                assert settings['직전 회차'] == 1248
                assert settings['직전 본번호'] == ', '.join(map(str, sorted(app.data.draws[-1])))
                assert '5가지 세부 구성마다 상위 2세트' in settings['고:중:저 구성']
                assert not any('연속 3개 금지' in str(row[1]) or 'n,n+7,n+14 금지' in str(row[1]) for row in result['설정'].values)
                assert list(result['추천번호'].iter_rows(min_row=2, values_only=True)) == [
                    (i + 1,) + r.numbers + (':'.join(map(str, r.composition)), ', '.join(':'.join(map(str, p)) for p in r.subcomposition)) for i, r in enumerate(first)]
                assert result['빈도그룹'].max_row == 46
                result.close()
                app.load_path(source)
                assert not app.recommendations
                with patch('lotto_gui.balanced_recommendations', return_value=first) as fresh:
                    app.analyze()
                    fresh.assert_called_once()
                assert app.revealing
                app.finish_reveal()
                assert not app.revealing
                app.prior_strength = float('nan')
                app.analyze()
                assert not app.recommendations and len(errors) == 1
                app.prior_strength = 412
                app.analyze()
                assert app.revealing
                # Selecting another file cancels both reveal and machine timers.
                try:
                    app.load_path(Path(tmp) / 'missing.xlsx')
                except ValueError:
                    pass
                assert app.data is None and not app.recommendations
                assert not app.revealing and not app.machine.running
                assert app._reveal_timer is None and app.machine._timer is None
                assert all(v.get().endswith('—') for v in app.group_vars)
                assert not app.emphasized_numbers
                assert all(str(label['foreground']) == '#687585' and 'bold' not in str(label['font']) for row in app.group_number_labels for label in row)
                assert all(label['text'] == '—' for row in app.number_labels for label in row)
                six_column = Path(tmp) / 'numbers_only.xlsx'
                wb = Workbook()
                rng6 = random.Random(101)
                for _ in range(412):
                    wb.active.append(rng6.sample(range(1, 46), 6))
                wb.save(six_column)
                wb.close()
                try:
                    app.load_path(six_column)
                    raise AssertionError('Draw is required to identify the previous round')
                except ValueError as exc:
                    assert 'Draw' in str(exc)
                assert app.data is None and not app.recommendations
            print('GUI_SMOKE_OK: all 413 rows, compact GUI, nested nine-group quotas, ranked group labels, font and copyright, black bold group maxima including ties, ten filtered sets, ranked reveal, 3D perspective scene, skip and cancellation, Excel export')
        finally:
            app.destroy()


if __name__ == '__main__':
    run()
