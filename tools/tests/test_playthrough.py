import copy
import csv
import json
import math
from pathlib import Path
import runpy
import sys
import tempfile
import time
import unittest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(TOOLS / 'tests'))
from ftlib import playthrough as pt
from offline_transport import OfflineSession, NAMESPACE

PLAN = TOOLS.parent / 'tests/game/playthrough/phase-a.json'
MAIN = runpy.run_path(str(TOOLS / 'playthrough'), run_name='playthrough_test')['main']
PLAY = runpy.run_path(str(TOOLS / 'play'), run_name='play_test')['main']
HOTDOG, TACOS = 'ba:itemname_hotdog', 'foodtrucks:itemname_tacos'


def txn(kind, amount, day, clock='08:00', balance=0):
    return {'type': kind, 'label': kind, 'amount': amount, 'balance': balance, 'day': day, 'time': clock}


def vehicle(stock, site='hells-kitchen', in_bay=True, x=0., z=0., open_=False, week=()):
    return {'id': 'truck-1', 'kind': 'truck', 'x': x, 'z': z, 'open': open_, 'stock': dict(stock), 'pieces': ['hotdoggrill'],
            'site': site, 'in_bay': in_bay, 'bay_site': site if in_bay else None, 'crew': ['a'], 'week': list(week), 'problem': None, 'legal': True}


def summary(day, sold=None, **lines):
    base = {k: 0.0 for k in ('sales', 'catering', 'stock_cost', 'wages', 'parking', 'permit', 'commissary_rent', 'overnight_fines', 'profit')}
    base.update(lines)
    return {'day': day, 'today': day, 'in_summary': False, 'fees_paid_at': [],
            'fleet': {'revenue': base['sales'], 'stock_cost': base['stock_cost'], 'licence': 0.0, 'event_places': 0.0, 'delivery_fees': 0.0, 'profit': 0.0},
            'vehicles': [{'id': 'truck-1', 'kind': 'truck', **base, 'sold': [{'item': k, 'units': n} for k, n in (sold or {}).items()],
                          'stops_served': 1, 'minutes_open': 60, 'stock_now': []}]}


def snap(day, clock, money, stock_site, stock_vehicle, summaries, transactions=(), orders=(), weekday='tuesday', **v):
    return {'label': f'day {day} {clock}', 'save': 'FT playtest', 'day': day, 'time': clock, 'weekday': weekday, 'money': money,
            'vehicles': [vehicle(stock_vehicle, **v)], 'stock': {'hells-kitchen': dict(stock_site)}, 'orders': list(orders),
            'spaces': {'truck-1': 'hells-kitchen'}, 'transactions': list(transactions),
            'summaries': {str(s['day']): s for s in summaries}, 'events': []}


class CheckTests(unittest.TestCase):
    def test_new_transactions_count_each_booking_once_even_when_two_are_equal(self):
        sale = txn(pt.SALES_TYPES[0], 13.0, 2, '10:00', 100)
        prev = snap(2, '05:00', 0, {}, {}, [], [txn(pt.RENT_TYPE, -41.1, 1, '00:00'), sale])
        cur = snap(3, '05:00', 0, {}, {}, [], [sale, sale, txn(pt.WAGE_TYPE, -110.0, 2, '00:00')])
        fresh = pt.new_transactions(prev, cur)
        self.assertEqual([t['type'] for t in fresh], [pt.SALES_TYPES[0], pt.WAGE_TYPE])
        with self.assertRaises(pt.Violation): pt.new_transactions(prev, snap(5, '05:00', 0, {}, {}, []))

    def test_money_reconciles_to_the_cent_and_stops_when_it_does_not(self):
        prev = snap(2, '05:00', 1_000_00, {}, {}, [])
        booked = [txn(pt.SALES_TYPES[1], 26.0, 2, '00:00', 1026), txn(pt.RENT_TYPE, -41.1, 3, '00:00', 984)]
        pt.check_money(prev, snap(3, '05:00', 1_000_00 + 2600 - 4110, {}, {}, [], booked))
        with self.assertRaises(pt.Violation) as caught:
            pt.check_money(prev, snap(3, '05:00', 1_000_00 + 2600 - 4110 + 100, {}, {}, [], booked))
        self.assertEqual(caught.exception.check, 'money')
        self.assertIn('off by $1.00', caught.exception.message)

    def test_a_days_books_line_up_with_the_game_line_by_line(self):
        day = summary(2, sales=26.0, wages=110.0, commissary_rent=41.1)
        books = [txn(pt.SALES_TYPES[1], 26.0, 2), txn(pt.WAGE_TYPE, -110.0, 2), txn(pt.RENT_TYPE, -41.1, 2),
                 txn(pt.ORDER_TYPE, -1500.0, 2), txn(pt.PURCHASE_TYPE, -15000.0, 2), txn(pt.WAGE_TYPE, -99.0, 3)]
        pt.check_day_books(2, books, day, 1500_00, 15000_00)
        self.assertEqual(pt.check_day_books(2, books, day, 1500_00, 15000_00), [])
        notes = pt.check_day_books(2, books, summary(2, sales=26.0, wages=100.0, commissary_rent=41.1), 1500_00, 15000_00)
        self.assertEqual(len(notes), 1)
        self.assertIn('wages', notes[0])
        self.assertEqual(len(pt.check_day_books(2, books + [txn('ba:transaction_rent', -900.0, 2)], day, 1500_00, 0)), 1)
        with self.assertRaises(pt.Violation) as caught:
            pt.check_day_books(2, books, summary(2, sales=26.0, wages=120.0, commissary_rent=41.1), 1500_00, 15000_00)
        self.assertIn('wages', caught.exception.message)
        with self.assertRaises(pt.Violation):
            pt.check_day_books(2, books, summary(2, sales=27.0, wages=110.0, commissary_rent=41.1), 1500_00, 15000_00)

    def test_stock_is_conserved_per_food_with_deliveries_and_sales(self):
        prev = snap(2, '05:00', 0, {HOTDOG: 920}, {HOTDOG: 40}, [summary(1), summary(2, {HOTDOG: 0})])
        cur = snap(3, '05:00', 0, {HOTDOG: 880 + 500}, {HOTDOG: 50}, [summary(2, {HOTDOG: 30}), summary(3, {})])
        delivered = [{'n': 1, 'site': 'hells-kitchen', 'item': HOTDOG, 'units': 500}]
        self.assertEqual(pt.check_stock(prev, cur, delivered), {'truck-1': {HOTDOG: 30}})
        with self.assertRaises(pt.Violation) as caught:
            pt.check_stock(prev, cur, [])
        self.assertIn('(+500)', caught.exception.message)
        lost = snap(3, '05:00', 0, {HOTDOG: 920 + 15}, {HOTDOG: 5}, [summary(2, {HOTDOG: 20}), summary(3, {})])
        with self.assertRaises(pt.Violation) as caught:
            pt.check_stock(prev, lost, [])
        self.assertIn('vanished', caught.exception.message)

    def test_sales_before_and_after_the_snapshot_hours_are_split_by_the_sold_counts(self):
        prev = snap(2, '05:00', 0, {}, {HOTDOG: 40}, [summary(1), summary(2, {HOTDOG: 3})])
        cur = snap(3, '05:00', 0, {}, {HOTDOG: 40 - 10 - 4}, [summary(2, {HOTDOG: 13}), summary(3, {HOTDOG: 4})])
        self.assertEqual(pt.sold_between(prev, cur, 'truck-1'), {HOTDOG: 14})
        pt.check_stock(prev, cur, [])

    def test_moves_want_each_vehicle_in_its_bay_or_at_an_overnight_stop(self):
        pt.check_moves(snap(3, '05:00', 0, {}, {}, []))
        away = snap(3, '05:00', 0, {}, {}, [], in_bay=False, x=100., z=50.)
        with self.assertRaises(pt.Violation) as caught: pt.check_moves(away)
        self.assertIn('not in its bay', caught.exception.message)
        night = [{'day': 'monday', 'stops': [{'open': '20:00', 'close': '02:00', 'x': 101., 'z': 50.}]}]
        pt.check_moves(snap(3, '05:00', 0, {}, {}, [], in_bay=False, x=100., z=50., week=night))
        with self.assertRaises(pt.Violation):
            pt.check_moves(snap(3, '05:00', 0, {}, {}, [], open_=True))
        mine = snap(3, '05:00', 0, {}, {}, [], in_bay=False, x=100., z=50., week=[{'day': 'monday', 'stops': [{'open': '11:00', 'close': '14:00', 'x': 0, 'z': 0}]}])
        mine['player_with'] = 'truck-1'
        self.assertEqual(pt.check_moves(mine, crewed_only=True), [])
        no_route = snap(3, '05:00', 0, {}, {}, [], in_bay=False, x=100., z=50.)
        pt.check_moves(no_route, crewed_only=True)
        problem = snap(3, '05:00', 0, {}, {}, [])
        problem['vehicles'][0]['problem'] = 'overlap'
        self.assertEqual(len(pt.check_moves(problem)), 1)

    def test_error_lines_stop_the_run(self):
        pt.check_events([{'kind': 'log', 'text': 'Street food sales paid in: …'}])
        with self.assertRaises(pt.Violation) as caught:
            pt.check_events([{'kind': 'log', 'day': 3, 'time': '10:00', 'text': '[Mod:Food Trucks] ERROR: Route: boom'}])
        self.assertEqual(caught.exception.check, 'log')

    def test_ledger_is_written_in_dollars_and_read_back(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'ledger.csv'
            prev = snap(2, '05:00', 1_000_00, {}, {HOTDOG: 40}, [])
            cur = snap(3, '05:00', 1_020_50, {}, {HOTDOG: 38}, [])
            rows = pt.ledger_rows(2, summary(2, {HOTDOG: 2}, sales=26.0, stock_cost=3.0), prev, cur, [], [],
                                  [txn(pt.SALES_TYPES[1], 26.0, 2), txn(pt.RENT_TYPE, -5.5, 2)])
            pt.append_ledger(path, rows)
            back = pt.read_ledger(path)
            self.assertEqual([r['vehicle'] for r in back], ['truck-1', 'fleet'])
            self.assertEqual((back[0]['revenue'], back[0]['money_after'], back[0]['game_day_total']), ('26.00', '1020.50', '20.50'))
            self.assertEqual(back[0]['sold'], f'{HOTDOG}:2')
            with path.open() as f: self.assertEqual(next(csv.reader(f)), list(pt.LEDGER_FIELDS))

    def test_balance_gaps_beyond_a_quarter_are_flagged_not_failed(self):
        ledger = [{'day': '2', 'vehicle': 'truck-1', 'revenue': '100.00'}, {'day': '3', 'vehicle': 'truck-1', 'revenue': '100.00'},
                  {'day': '1', 'vehicle': 'truck-1', 'revenue': '0.00'}, {'day': '2', 'vehicle': 'fleet', 'revenue': '200.00'}]
        expected = {'vehicles': [{'id': 'truck-1', 'kind': 'truck', 'days': {d: {'revenue': 90.0} for d in pt.WEEK}}]}
        row = pt.compare_balance(ledger, expected, from_day=2)[0]
        self.assertEqual((row['actual'], row['expected'], row['days'], row['outside']), (200_00, 180_00, 2, False))
        expected['vehicles'][0]['days']['tuesday'] = {'revenue': 20.0}
        self.assertTrue(pt.compare_balance(ledger, expected, from_day=2)[0]['outside'])


class OfflineCheckTests(unittest.TestCase):
    """check over a run folder: every window and check on its own, gaps reported as not checkable."""

    def folder(self, snaps, orders=()):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__('shutil').rmtree(folder))
        (folder / 'run.json').write_text(json.dumps({'mode': 'watch', 'plan': {'vehicles': []}, 'vehicles': {}, 'purchases': [], 'orders': list(orders)}))
        (folder / 'snapshots.jsonl').write_text(''.join(json.dumps(s) + '\n' for s in snaps))
        return folder

    def test_orders_count_only_in_the_window_they_arrive_and_every_check_runs(self):
        a = snap(1, '08:00', 1000_00, {}, {}, [summary(1, {})])
        b = snap(2, '05:00', 1000_00, {}, {}, [summary(1, {}), summary(2, {})])
        c = snap(3, '05:00', 1000_00 - 750_00, {HOTDOG: 500}, {}, [summary(2, {}), summary(3, {})], [txn(pt.ORDER_TYPE, -750.0, 2)])
        d = snap(4, '05:00', 1000_00 - 750_00 + 1, {HOTDOG: 500}, {}, [summary(3, {}), summary(4, {})], [txn(pt.ORDER_TYPE, -750.0, 2)])
        d['stock'] = None
        for s in (a, b, c, d): s['label'] = f"day {s['day']} 05:00"; s['vehicles'] = []
        orders = [{'n': 1, 'site': 'hells-kitchen', 'item': HOTDOG, 'units': 500, 'total': 750.0, 'due_day': 2, 'goods': 750_00},
                  {'n': 3, 'site': 'hells-kitchen', 'item': 'ba:itemname_burger', 'units': 1500, 'total': 900.0, 'due_day': 9, 'goods': 900_00}]
        results, _ = pt.check_folder(self.folder([a, b, c, d], orders))
        status = {(r['window'], r['check']): r['status'] for r in results}
        self.assertEqual(status[('day 1 05:00 to day 2 05:00', 'stock')], 'pass')
        self.assertEqual(status[('day 2 05:00 to day 3 05:00', 'stock')], 'pass')
        self.assertEqual(status[('day 2 05:00 to day 3 05:00', 'books')], 'pass')
        self.assertEqual(status[('day 3 05:00 to day 4 05:00', 'stock')], 'not checkable')
        self.assertEqual(status[('day 3 05:00 to day 4 05:00', 'money')], 'fail')
        self.assertEqual(status[('day 3 05:00 to day 4 05:00', 'moves')], 'pass')
        self.assertEqual(len(results), 3 * len(pt.CHECKS))

    def test_the_games_own_errors_are_notes_and_ours_fail(self):
        game = {'kind': 'unity_error', 'day': 3, 'time': '11:30', 'text': 'NullReferenceException\nUI.Components.ReorderableList.InitializeItems ()'}
        self.assertEqual(len(pt.check_events([game, game])), 1)
        with self.assertRaises(pt.Violation):
            pt.check_events([{**game, 'text': 'NullReferenceException\nFoodTrucks.CartSelling.Tick ()'}])


class PlaythroughRunTests(unittest.TestCase):
    """Setup and three days against the mock bridge, which models money (every charge a transaction), stock (deliveries,
    the crews' morning loads and sales) and the crews' routes, so the checks have something to catch."""

    def setUp(self):
        self.session = OfflineSession().__enter__()
        self.addCleanup(self.session.__exit__, None, None, None)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.lines = []

    def main(self, *argv):
        return MAIN(['--dir', self.folder.name, *argv], bridge=self.session.bridge, out=self.lines.append)

    def test_refuses_a_save_not_named_ft_playtest(self):
        self.assertEqual(self.main('setup', str(PLAN), '--run', 'x'), 2)
        self.assertIn("starts with 'FT playtest'", self.lines[-1] if 'STOPPED' in self.lines[-1] else self.lines[-2])
        self.assertEqual(self.session.mock.state['vehicles'], [])

    def test_setup_and_three_days_pass_every_check(self):
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.assertEqual(self.main('setup', str(PLAN), '--run', 'a'), 0, self.lines)
        run = Path(self.folder.name) / 'a'
        meta = json.loads((run / 'run.json').read_text())
        self.assertEqual(set(meta['vehicles']), {'cart'})
        self.assertEqual([p['cents'] for p in meta['purchases']], [1200_00])
        state = self.session.mock.read_state()
        types = {t['type'] for t in state['transactions_today']}
        self.assertIn('ba:transaction_vehiclebought', types)
        self.assertEqual(self.main('run', '--run', 'a', '--days', '3', '--reload-every', '2'), 0, self.lines)
        self.assertTrue(any("reloaded 'FT playtest d3'" in line for line in self.lines))
        ledger = pt.read_ledger(run / 'ledger.csv')
        self.assertEqual(sorted({int(r['day']) for r in ledger}), [1, 2, 3, 4])
        self.assertEqual(len(ledger), 4 * 2)
        for r in ledger:
            if r['vehicle'] != 'fleet' and int(r['day']) >= 2:
                self.assertGreater(float(r['revenue']), 0)
                self.assertEqual(r['stops_served'], '3')
        row = next(v for v in self.session.mock.day_summary({'day': 2})['vehicles'] if v['id'] == meta['vehicles']['cart'])
        self.assertEqual(len(row['visits']), 3)
        self.assertTrue(all(v['minutes'] > 0 for v in row['visits']))
        self.assertAlmostEqual(sum(v['sales'] for v in row['visits']), row['sales'])
        source = (TOOLS.parent / 'unity/FoodTrucks/Scripts/TestBridgePlaythrough.cs').read_text(encoding='utf-8')
        for key in row['visits'][0]:
            self.assertIn(f'["{key}"]', source)
        self.assertEqual(len(meta['plan']['changes']), 2)
        self.assertEqual(len(json.loads((run / 'run.json').read_text())['changes_done']), 2)
        self.assertEqual(self.main('check', '--run', 'a'), 0, self.lines)
        self.assertEqual(self.main('report', '--run', 'a', '--balance', 'off'), 0)
        report = (run / 'report.md').read_text()
        self.assertIn('Every check passed', report)
        self.assertIn('| Day |', report)
        saves = [n for n in self.session.mock.saves if n.startswith('FT playtest d')]
        self.assertEqual(sorted(saves), ['FT playtest d1', 'FT playtest d2', 'FT playtest d3', 'FT playtest d4', 'FT playtest d5'])

    def test_growth_buys_the_truck_once_money_less_the_reserve_covers_it(self):
        plan = json.loads(PLAN.read_text())
        plan['growth'].update(enabled=True, reserve=1000)
        path = Path(self.folder.name) / 'grow.json'
        path.write_text(json.dumps(plan))
        with self.session.mock.lock:
            self.session.mock.state['money'] = 40000.0
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.assertEqual(self.main('setup', str(path), '--run', 'g'), 0, self.lines)
        self.assertEqual(self.main('run', '--run', 'g', '--days', '3', '--reload-every', '0'), 0, self.lines)
        meta = json.loads((Path(self.folder.name) / 'g' / 'run.json').read_text())
        self.assertEqual(meta['grown']['day'], 3)
        self.assertTrue(meta['grown']['ready'])
        self.assertEqual(sorted(p['kind'] for p in meta['purchases']), ['cart', 'truck'])
        truck = meta['vehicles']['truck']
        rows = [r for r in pt.read_ledger(Path(self.folder.name) / 'g' / 'ledger.csv') if r['vehicle'] == truck]
        self.assertGreater(float(next(r for r in rows if r['day'] == '4')['revenue']), 0)
        self.assertEqual(self.main('report', '--run', 'g', '--balance', 'off'), 0)
        self.assertIn('growth: truck', (Path(self.folder.name) / 'g' / 'report.md').read_text())

    def test_stock_that_vanishes_stops_the_run_with_the_food_and_place(self):
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.assertEqual(self.main('setup', str(PLAN), '--run', 'b'), 0, self.lines)
        with self.session.mock.lock:
            line = next(s for s in self.session.mock.state['commissary']['stock'] if s['key'] == HOTDOG)
            line['amount'] -= 7
        self.assertEqual(self.main('run', '--run', 'b', '--days', '2'), 2)
        stopped = json.loads((Path(self.folder.name) / 'b' / 'run.json').read_text())['stopped']
        self.assertEqual(stopped['check'], 'stock')
        self.assertIn(HOTDOG, stopped['message'])
        self.assertIn('-7', stopped['message'])
        self.assertEqual(self.main('run', '--run', 'b', '--days', '1'), 2)

    def test_money_that_moves_without_a_transaction_stops_the_run(self):
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.assertEqual(self.main('setup', str(PLAN), '--run', 'c'), 0, self.lines)
        with self.session.mock.lock:
            self.session.mock.state['money'] += 5
        self.assertEqual(self.main('run', '--run', 'c', '--days', '1'), 2)
        stopped = json.loads((Path(self.folder.name) / 'c' / 'run.json').read_text())['stopped']
        self.assertEqual(stopped['check'], 'money')
        self.assertIn('off by $5.00', stopped['message'])


class BridgeOpsParityTests(unittest.TestCase):
    """The new bridge ops in the mock, against the game side's source for their keys and messages."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.mock = NAMESPACE['Mock'](self.folder.name)
        self.source = ''.join((TOOLS.parent / 'unity/FoodTrucks/Scripts' / name).read_text()
                              for name in ('TestBridgePlaythrough.cs', 'TestBridgeWorld.cs', 'TestBridgeState.cs'))
        self.core = (TOOLS.parent / 'Core/Fleet/StopEdit.cs').read_text()

    def refused(self, cmd, args, text):
        with self.assertRaises(ValueError) as exc:
            self.mock.call(cmd, args)
        self.assertEqual(str(exc.exception), text)

    def test_cart_open_places_the_player_opposite_customers_and_allows_walking_away(self):
        v = self.mock.spawn('cart')
        v.update(x=20., z=30., pieces=[{'item': 'hotdoggrill', 'units': 40, 'cap': 40}],
                 stock=[{'item': 'Hotdog', 'key': HOTDOG, 'amount': 40}])
        self.mock.state['licence']['until_day'] = 60
        player = self.mock.state['player']
        for heading in (0., 45., 90., 180., 270.):
            with self.subTest(heading=heading):
                v['heading'] = heading
                player.update(x=20., z=29., heading=heading)
                self.assertTrue(self.mock.operate(v, 'open')['done'])
                angle = math.radians(heading)
                self.assertAlmostEqual(player['x'], v['x']-.85*math.cos(angle))
                self.assertAlmostEqual(player['z'], v['z']+.85*math.sin(angle))
                self.assertAlmostEqual(player['heading'], (heading+90)%360)
                self.assertIsNone(player['in_vehicle'])
                self.assertIsNone(player['at_hatch'])
                self.assertEqual(self.mock.serving(v), 'player')
                player.update(x=40., z=30.)
                self.assertEqual(self.mock.serving(v), 'nobody')
                self.mock.operate(v, 'close')
                self.assertEqual((player['x'], player['z']), (40., 30.))

    def test_kerbside_cart_refuses_end_service_and_leaves_player_where_they_stand(self):
        v = self.mock.spawn('cart')
        v.update(x=20., z=30., pieces=[{'item': 'hotdoggrill', 'units': 40, 'cap': 40}],
                 stock=[{'item': 'Hotdog', 'key': HOTDOG, 'amount': 40}])
        self.mock.state['licence']['until_day'] = 60
        player = self.mock.state['player']
        for side in (-1, 1):
            for heading in (0., 45., 90., 180., 270.):
                for available in ('front', 'rear', 'none'):
                    with self.subTest(side=side, heading=heading, available=available):
                        angle = math.radians(heading)
                        outward = (side*math.cos(angle), -side*math.sin(angle))
                        forward = (math.sin(angle), math.cos(angle))
                        tested = []

                        def safe(vehicle, point):
                            dx, dz = point[0]-vehicle['x'], point[2]-vehicle['z']
                            tested.append((dx, dz))
                            pavement = dx*outward[0]+dz*outward[1] >= -.001
                            reachable = available == 'front' or (available == 'rear' and dx*forward[0]+dz*forward[1] < 0)
                            return pavement and reachable

                        self.mock.cart_serving_safe = safe
                        v.update(heading=heading, hatch_side='left' if side < 0 else 'right')
                        player.update(x=20., y=v['y'], z=29., heading=15.)
                        before = {k: player[k] for k in ('x', 'y', 'z', 'heading')}
                        self.assertTrue(self.mock.operate(v, 'open')['done'])
                        self.assertEqual(len(tested), 1)
                        self.assertEqual({k: player[k] for k in before}, before)
                        self.assertTrue(any('player left where they stand' in e['text'] for e in self.mock.events(0)['events']))
                        self.mock.operate(v, 'close')

    def test_vehicle_buy_charges_the_dealers_price_as_the_games_purchase(self):
        money = self.mock.state['money']
        reply = self.mock.call('vehicle', {'op': 'buy', 'kind': 'truck'})
        self.assertEqual(set(reply), {'done', 'id', 'kind', 'price', 'money', 'notices', 'state'})
        self.assertEqual((reply['done'], reply['kind'], reply['price']), (True, 'truck', 15000.0))
        self.assertEqual(self.mock.state['money'], money - 15000)
        t = self.mock.read_state()['transactions_today'][-1]
        self.assertEqual((t['type'], t['amount']), ('ba:transaction_vehiclebought', -15000.0))
        self.assertIn('"ba:transaction_vehiclebought"', self.source)
        self.assertEqual(self.mock.call('vehicle', {'op': 'buy', 'kind': 'cart'})['price'], 1200.0)
        self.mock.state['money'] = 100.0
        text = 'Not enough money for the truck: it costs $15,000.00 and the player has $100.00.'
        self.refused('vehicle', {'op': 'buy', 'kind': 'truck'}, text)
        self.assertIn('Not enough money for the {kind}: it costs {CartSelling.Money(cents)} and the player has', self.source)
        self.refused('vehicle', {'op': 'buy', 'kind': 'van'}, "Unknown kind 'van': truck or cart.")
        self.assertIn("Unknown kind '{kind}': truck or cart.", self.source)
        for key in ('done', 'id', 'kind', 'price', 'money', 'notices', 'state'):
            self.assertIn(f'["{key}"]', self.source)

    def test_day_summary_shape_and_guard(self):
        v = self.mock.spawn('truck')
        reply = self.mock.call('day_summary', {})
        self.assertEqual(set(reply), {'day', 'today', 'in_summary', 'fleet', 'fees_paid_at', 'vehicles'})
        self.assertEqual(set(reply['fleet']), {'revenue', 'stock_cost', 'licence', 'event_places', 'delivery_fees', 'profit'})
        row = reply['vehicles'][0]
        self.assertEqual(row['id'], v['id'])
        keys = {'id', 'kind', 'sales', 'catering', 'stock_cost', 'wages', 'parking', 'permit', 'commissary_rent', 'overnight_fines',
                'profit', 'sold', 'stops_served', 'minutes_open', 'visits', 'stock_now'}
        self.assertEqual(set(row), keys)
        self.assertEqual(row['visits'], [])
        for key in keys | set(reply) | set(reply['fleet']):
            self.assertIn(f'["{key}"]', self.source)
        self.refused('day_summary', {'day': 5}, 'day is a whole day number from 1 to today (1).')
        self.assertIn('day is a whole day number from 1 to today ({today}).', self.source)

    def test_route_add_stop_by_address_and_paste_day(self):
        v = self.mock.spawn('cart')
        reply = self.mock.call('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'ba:street_thirdstreet#6'})
        self.assertTrue(reply['done'])
        self.assertEqual(set(reply), {'done', 'address', 'x', 'z', 'heading', 'distance', 'days', 'notices', 'state'})
        self.assertEqual([d['day'] for d in reply['days']], list(pt.WEEK))
        again = self.mock.call('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'ba:street_secondavenue#4', 'days': ['monday']})
        week = again['state']['route']['week']
        self.assertEqual([(s['open'], s['close']) for s in week[0]['stops']], [('11:00', '14:00'), ('14:00', '17:00')])
        self.assertEqual(len(week[1]['stops']), 1)
        pasted = self.mock.call('route', {'op': 'paste_day', 'vehicle': v['id'], 'from': 'monday', 'to': ['tuesday']})
        self.assertEqual(len(pasted['state']['route']['week'][1]['stops']), 2)
        self.refused('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'Third Street 6'},
                     '"address" is a building\'s address as the game writes it, ba:street_<name>#<number>; got \'Third Street 6\'.')
        self.refused('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'ba:street_thirdstreet#999'},
                     'no building at ba:street_thirdstreet#999 in this city')
        self.refused('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'ba:street_thirdstreet#6', 'open': '11:00'},
                     'Give both "open" and "close", or neither for the default hours.')
        self.refused('route', {'op': 'paste_day', 'vehicle': v['id'], 'from': 'someday', 'to': 'all'}, "Unknown day 'someday': monday to sunday.")
        self.refused('route', {'op': 'move', 'vehicle': v['id']}, "Unknown route op 'move': add_stop, paste_day, edit_stop.")
        for text in ('Give both \\"open\\" and \\"close\\", or neither for the default hours.', "Unknown route op '{op}': add_stop, paste_day, edit_stop.",
                     "Unknown day '{name}': monday to sunday.", 'no building at {address} in this city'):
            self.assertIn(text, self.source)
        for key in ('done', 'address', 'x', 'z', 'heading', 'distance', 'days', 'added', 'stops', 'problem'):
            self.assertIn(f'["{key}"]', self.source)
        self.mock.state['save'] = 'Non-FT mock'
        with self.assertRaises(ValueError): self.mock.call('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'ba:street_thirdstreet#6'})

    def test_route_edit_stop_changes_the_hours_of_one_stop(self):
        v = self.mock.spawn('cart')
        self.mock.call('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'ba:street_thirdstreet#6', 'days': ['monday', 'tuesday']})
        self.mock.call('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'ba:street_secondavenue#4', 'days': ['monday']})
        reply = self.mock.call('route', {'op': 'edit_stop', 'vehicle': v['id'], 'index': 0, 'close': '13:00'})
        self.assertEqual(set(reply), {'done', 'problem', 'vehicle', 'index', 'day', 'open', 'close', 'notices', 'state'})
        self.assertEqual((reply['done'], reply['problem'], reply['index'], reply['day'], reply['open'], reply['close']),
                         (True, None, 0, 'monday', '11:00', '13:00'))
        self.assertEqual([(s['open'], s['close']) for s in reply['state']['route']['week'][0]['stops']], [('11:00', '13:00'), ('14:00', '17:00')])
        by_stop = self.mock.call('route', {'op': 'edit_stop', 'vehicle': v['id'], 'day': 'monday', 'stop': 1, 'open': '15:00', 'close': '02:00'})
        self.assertEqual((by_stop['index'], by_stop['open'], by_stop['close']), (1, '15:00', '26:00'))
        by_address = self.mock.call('route', {'op': 'edit_stop', 'vehicle': v['id'], 'day': 'tuesday', 'address': 'ba:street_thirdstreet#6', 'open': '12:00'})
        self.assertEqual((by_address['index'], by_address['day'], by_address['open'], by_address['close']), (2, 'tuesday', '12:00', '14:00'))
        refused = self.mock.call('route', {'op': 'edit_stop', 'vehicle': v['id'], 'index': 1, 'open': '12:00'})
        self.assertEqual((refused['done'], refused['problem'], refused['open'], refused['close']), (False, 'Overlap', '15:00', '26:00'))
        for args, text in (
                ({'index': 0, 'day': 'monday', 'close': '12:00'}, 'Name the stop one way: "index" alone, or "day" with "stop" or "address".'),
                ({'day': 'monday', 'stop': 0, 'address': 'ba:street_thirdstreet#6', 'close': '12:00'}, 'Give "stop" or "address", not both.'),
                ({'close': '12:00'}, 'Name the stop: "index", or "day" with "stop" or "address".'),
                ({'stop': 0, 'close': '12:00'}, '"stop" and "address" need "day".'),
                ({'day': 'monday', 'close': '12:00'}, 'With "day", give "stop" or "address".'),
                ({'index': 3, 'close': '12:00'}, 'No stop at index 3: the week has 3 stops (0 to 2).'),
                ({'day': 'sunday', 'stop': 0, 'close': '12:00'}, 'No stop 0 on sunday: it has no stops.'),
                ({'day': 'monday', 'address': 'ba:street_firstavenue#1', 'close': '12:00'}, 'No stop by that address on monday.'),
                ({'index': 0}, 'Give "open", "close" or both, as "HH:MM".'),
                ({'index': 1.5, 'close': '12:00'}, '"index" is a whole number from 0.'),
                ({'index': 0, 'close': '25:00'}, '"close" must be "HH:MM".')):
            with self.subTest(args=args):
                self.refused('route', {'op': 'edit_stop', 'vehicle': v['id'], **args}, text)
        for text in ('Name the stop one way: \\"index\\" alone, or \\"day\\" with \\"stop\\" or \\"address\\".',
                     'Give \\"stop\\" or \\"address\\", not both.', 'With \\"day\\", give \\"stop\\" or \\"address\\".',
                     'No stop at index {index.Value}: the week has {Counted(stops.Count)}.', 'No stop by that address on {name}.',
                     'Give \\"open\\", \\"close\\" or both, as \\"HH:MM\\".', '{id} has no route to edit.',
                     '\\"{key}\\" is a whole number from 0.'):
            self.assertIn(text, self.source + self.core)
        for key in ('vehicle', 'index', 'day', 'open', 'close', 'problem'):
            self.assertIn(f'["{key}"]', self.source)
        for call in ('StopEdit.Pick(', 'StopEdit.Apply(new HireSchedules(rules.Fleet)', 'StopEdit.MustClose(', 'CartSelling.CloseByCrew(vehicle, now)',
                     'RouteStops.Changed(vehicle)'):
            self.assertIn(call, self.source)

    def test_route_edit_stop_refuses_a_missing_or_unknown_vehicle(self):
        v = self.mock.spawn('cart')
        self.mock.call('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'ba:street_thirdstreet#6', 'days': ['monday']})
        self.refused('route', {'op': 'edit_stop', 'index': 0, 'close': '13:00'}, 'Missing "vehicle": the food vehicle\'s id.')
        self.refused('route', {'op': 'edit_stop', 'vehicle': 'nope', 'index': 0, 'close': '13:00'}, f"No food cart or truck with id 'nope'. Food vehicles: {v['id']}.")
        self.assertIn('var id = Need(args, "vehicle", "the food vehicle\'s id");\n            var instance = FoodVehicle(id);', self.source)
        self.assertIn("No food cart or truck with id '{id}'.", self.source)

    def test_route_edit_stop_by_address_names_only_the_stop_at_that_buildings_pitch(self):
        v = self.mock.spawn('cart')
        self.mock.call('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'ba:street_broadwaystreet#1', 'days': ['monday']})
        self.refused('route', {'op': 'edit_stop', 'vehicle': v['id'], 'day': 'monday', 'address': 'ba:street_broadwaystreet#2', 'close': '13:00'},
                     'No stop by that address on monday.')
        reply = self.mock.call('route', {'op': 'edit_stop', 'vehicle': v['id'], 'day': 'monday', 'address': 'ba:street_broadwaystreet#1', 'close': '13:00'})
        self.assertEqual((reply['done'], reply['close']), (True, '13:00'))
        for call in ('StopPicker.Snap(kind, doors[0]', 'StopEdit.AtSpot(spot.Position.x, spot.Position.z)'):
            self.assertIn(call, self.source)

    def test_route_edit_stop_refuses_an_overnight_close_into_the_next_days_stop(self):
        v = self.mock.spawn('cart')
        for day, open_at, close_at in (('monday', '20:00', '23:00'), ('tuesday', '01:00', '03:00'), ('sunday', '20:00', '23:00')):
            self.mock.call('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'ba:street_thirdstreet#6', 'days': [day], 'open': open_at, 'close': close_at})
        self.mock.call('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'ba:street_thirdstreet#6', 'days': ['monday'], 'open': '00:30', 'close': '02:00'})
        for day, close_at in (('monday', '02:00'), ('sunday', '01:00')):
            with self.subTest(day=day):
                refused = self.mock.call('route', {'op': 'edit_stop', 'vehicle': v['id'], 'day': day, 'stop': 1 if day == 'monday' else 0, 'close': close_at})
                self.assertEqual((refused['done'], refused['problem'], refused['open'], refused['close']), (False, 'Overlap', '20:00', '23:00'))
        fits = self.mock.call('route', {'op': 'edit_stop', 'vehicle': v['id'], 'day': 'monday', 'stop': 1, 'close': '00:30'})
        self.assertEqual((fits['done'], fits['close']), (True, '24:30'))

    def test_a_route_to_do_names_the_days_with_nobody_on_shift(self):
        v = self.mock.spawn('cart')
        self.mock.call('debug', {'action': 'hire'})
        self.mock.call('crew', {'op': 'assign', 'vehicle': v['id'], 'employee_id': self.mock.read_state()['employees'][0]['id']})
        self.mock.call('route', {'op': 'add_stop', 'vehicle': v['id'], 'address': 'ba:street_thirdstreet#6'})
        todo = next(x for x in self.mock.read_state()['vehicles'] if x['id'] == v['id'])['todos'][0]
        self.assertEqual((todo['kind'], todo['text']), ('route_problem', 'Route: nobody on shift Monday to Sunday'))
        self.mock.call('crew', {'op': 'auto_schedule', 'vehicle': v['id']})
        employee = self.mock.read_state()['vehicles'][0]['route']['shifts'][0]['id']
        for day in ('saturday', 'sunday'):
            self.mock.call('crew', {'op': 'schedule', 'vehicle': v['id'], 'employee_id': employee, 'day': day, 'start': 10, 'end': 10})
        todo = next(x for x in self.mock.read_state()['vehicles'] if x['id'] == v['id'])['todos'][0]
        self.assertEqual(todo['text'], 'Route: nobody on shift Saturday and Sunday')
        self.assertEqual(NAMESPACE['week_days'](['friday', 'monday', 'wednesday']), 'Monday, Wednesday and Friday')
        self.assertIn('["text"] = t.Text', self.source)
        self.assertIn('data["cause"] = RouteCauseText(task.itemInstanceId)', (TOOLS.parent / 'unity/FoodTrucks/Scripts/VehicleTodos.cs').read_text())

    def test_the_players_life_ops_match_the_game_side(self):
        life = (TOOLS.parent / 'unity/FoodTrucks/Scripts/TestBridgeLife.cs').read_text()
        world = (TOOLS.parent / 'unity/FoodTrucks/Scripts/TestBridgeWorld.cs').read_text()
        ui = (TOOLS.parent / 'unity/FoodTrucks/Scripts/TestBridgeUi.cs').read_text()
        listed = self.mock.call('use', {'op': 'list'})
        self.assertEqual(set(listed), {'radius', 'inside', 'things'})
        for key in set(listed) | {'id', 'kind', 'name', 'click', 'x', 'z', 'distance', 'address', 'business', 'for_rent', 'yours', 'sells', 'sells_key'}:
            self.assertIn(f'["{key}"]', life)
        self.mock.state['clock']['paused'] = False
        clicked = self.mock.call('use', {'op': 'click', 'id': 1})
        self.assertEqual(set(clicked), {'clicked', 'kind', 'click', 'handled', 'why', 'placing_cancelled', 'still_walking', 'still_entering', 'inside', 'inside_before', 'open', 'notices', 'x', 'z'})
        for key in clicked:
            self.assertIn(f'["{key}"]', life)
        rode = self.mock.call('taxi', {'address': 'ba:street_thirdstreet#6'})
        self.assertEqual(set(rode), {'done', 'address', 'fare', 'minutes', 'money', 'notices', 'x', 'z'})
        for key in rode:
            self.assertIn(f'["{key}"]', life)
        texts = ['No taxi is waiting for you: click a taxi in the street first (use list shows the ones near you; use click gets in), then say where to.',
                 "Your hands are empty: food you buy comes in a bag to eat from.", "You can place furniture only inside a building you rent.",
                 "You aren't holding a box of furniture (shops pack what you buy in a box).", "You're not inside a building.",
                 "The game is paused: the walk over takes real time. Set a speed first."]
        self.refused('taxi', {'address': 'ba:street_thirdstreet#6'}, texts[0])
        self.refused('eat', {}, texts[1])
        self.refused('use', {'op': 'right_click', 'id': 1}, "Unknown use op 'right_click': list or click.")
        self.assertIn("Unknown use op '{op}': list or click.", life)
        self.mock.dialog = 'agency'
        self.refused('call', {'contact': 'the_city_of_new_york'}, "You're in a call or a conversation already: finish it first (its own buttons, or ui escape).")
        self.assertIn("You're in a call or a conversation already: finish it first (its own buttons, or ui escape).", life)
        self.mock.dialog = 'closed'
        self.refused('place', {'x': 1, 'z': 1}, texts[2])
        self.refused('walk', {'place': 'exit'}, texts[4])
        self.mock.state['clock']['paused'] = True
        self.mock.call('use', {'op': 'list'})
        self.refused('use', {'op': 'click', 'id': 1}, texts[5])
        for text in texts:
            self.assertIn(text, life + world)
        self.assertEqual({c['id'] for c in self.mock.call('call', {'op': 'list'})['contacts']}, {'the_city_of_new_york'})
        self.assertIn('the_city_of_new_york', (TOOLS.parent / 'unity/FoodTrucks/Scripts/CityLicensing.cs').read_text())
        fleet = (TOOLS.parent / 'unity/FoodTrucks/Scripts/FleetRecruiting.cs').read_text()
        patches = (TOOLS.parent / 'unity/FoodTrucks/Scripts/Patches.cs').read_text()
        rules = (TOOLS.parent / 'tests/game/logchecks/0.9.10.txt').read_text()
        for method in ('NoBusinesses', 'OnRecruitmentSettingsSet', 'OnEnable', 'SelectBusiness', 'SetUpContract'):
            self.assertIn(f'"{method}"', patches)
            self.assertIn(f'.{method}', rules)
        for line in ('Fleet recruiting: the agency offers a campaign for the street food fleet (no building business).',
                     'Fleet recruiting: campaign for '):
            self.assertIn(line, fleet)
        self.assertIn('FleetRecruiting.EndForUninstall()', (TOOLS.parent / 'unity/FoodTrucks/Scripts/Uninstall.cs').read_text())
        for key in ('contact', 'name', 'calling', 'open', 'contacts', 'category', 'unread', 'app', 'item', 'done', 'hunger', 'energy', 'placed', 'why', 'rotation'):
            self.assertIn(f'["{key}"]', life)
        for key in ('name', 'amount', 'shows_time'):
            self.assertIn(f'["{key}"]', (TOOLS.parent / 'unity/FoodTrucks/Scripts/TestBridgeCommands.cs').read_text())
        for key in ('value', 'min', 'max', 'whole_numbers', 'on'):
            self.assertIn(f'["{key}"]', ui)
        self.assertIn('case "set":', ui)
        state = self.mock.read_state()['player']
        for key in ('hands', 'inside', 'homes', 'riding'):
            self.assertIn(key, state)
            self.assertIn(f'["{key}"]', self.source)
        self.assertIn('["warnings"]', (TOOLS.parent / 'unity/FoodTrucks/Scripts/TestBridgeCommands.cs').read_text())
        self.mock.state['save'] = 'Non-FT mock'
        for cmd, args in (('taxi', {'address': 'ba:street_thirdstreet#6'}), ('eat', {}), ('place', {'x': 1, 'z': 1}), ('phone', {'app': 'contacts'}),
                          ('call', {'contact': 'the_city_of_new_york'}), ('use', {'op': 'click', 'id': 1})):
            with self.assertRaises(ValueError): self.mock.call(cmd, args)

    def test_transactions_carry_the_balance_after_them(self):
        self.mock.call('vehicle', {'op': 'buy', 'kind': 'cart'})
        t = self.mock.read_state()['transactions_today'][-1]
        self.assertEqual(t['balance'], 20000 - 1200)
        self.assertIn('["balance"] = Math.Round(t.balance, 2)', self.source)


if __name__ == '__main__':
    unittest.main()


class BlindPlayTests(unittest.TestCase):
    """tools/play, the tester's only controls, and the referee watching it (playthrough watch)."""

    def setUp(self):
        self.session = OfflineSession().__enter__()
        self.addCleanup(self.session.__exit__, None, None, None)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.stop = str(Path(self.folder.name) / 'STOP')
        self.lines = []

    def play(self, *argv):
        self.lines.clear()
        return PLAY(list(argv), bridge=self.session.bridge, out=self.lines.append, stop_file=self.stop,
                    memory=str(Path(self.folder.name) / 'memory.json'))

    def ride(self, address):
        """Into the taxi waiting in the street, then to the address."""
        self.session.bridge.call('time', {'speed': 1})
        self.assertEqual(self.play('use'), 0, self.lines)
        taxi = next(line for line in self.lines if 'Taxi' in line).split(']')[0][1:]
        self.assertEqual(self.play('use', taxi), 0, self.lines)
        self.assertEqual(self.play('go', address), 0, self.lines)
        self.assertIn('The taxi set you down', self.lines[0])

    def ui_click(self, text):
        self.assertEqual(self.play('ui', 'click', text), 0, self.lines)

    def thing(self, name):
        self.assertEqual(self.play('use'), 0, self.lines)
        return next(line for line in self.lines if name in line).split(']')[0][1:]

    def licence_by_phone(self):
        self.assertEqual(self.play('call', 'The City of New York'), 0, self.lines)
        self.assertEqual(self.play('ui', 'list'), 0, self.lines)
        buy = next(line for line in self.lines if 'Buy a licence' in line).split('] ', 1)[1]
        self.ui_click(buy)
        self.ui_click('Vehicle permits')
        self.assertEqual(self.play('ui', 'list'), 0, self.lines)
        self.ui_click(next(line for line in self.lines if 'Buy the permit' in line).split('] ', 1)[1])
        self.ui_click('Hang up')

    def hire_candidate(self):
        with self.session.mock.lock:
            self.session.mock.life['candidates'].append({'id': 'candidate-1', 'name': 'Mock candidate', 'skill': 55., 'satisfaction': 100., 'wage': 11.})
        self.assertEqual(self.play('phone', 'employees'), 0, self.lines)
        self.ui_click('Hire Mock candidate')
        self.ui_click('Close')
        return self.session.mock.read_state()['employees'][0]['id']

    def test_the_manual_lists_the_commands_and_nothing_else_is_there(self):
        import contextlib, io
        text = io.StringIO()
        with contextlib.redirect_stdout(text), self.assertRaises(SystemExit):
            PLAY(['--help'])
        for command in ('look', 'places', 'go ADDRESS', 'walk X Z', 'map filters', 'buy truck|cart', 'order SITE', 'crew assign', 'route add', 'time until',
                        'use [--radius M]', 'eat [ITEM]', 'place X Z', 'phone APP', 'call list', 'ui set ID VALUE', 'How the city works',
                        'drive VEHICLE PLACE', 'bay:SITE', 'stop:N'):
            self.assertIn(command, text.getvalue())
        hints = text.getvalue().split('How the city works', 1)[1].split('If the referee', 1)[0]
        self.assertNotRegex(hints, r'\$|\d')
        import argparse
        names = set(runpy.run_path(str(TOOLS / 'play'), run_name='play_test')['parser']()._subparsers._group_actions[0].choices)
        self.assertEqual(names, {'look', 'notices', 'places', 'go', 'walk', 'map', 'screen', 'ui', 'time', 'buy', 'vehicle', 'order',
                                 'crew', 'price', 'route', 'save', 'load', 'use', 'eat', 'place', 'floorplan', 'drop', 'pickup', 'handtruck', 'phone', 'call', 'drive', 'work', 'licence'})
        for argv in (['money', 'set', '1000000'], ['licence'], ['hire'], ['teleport', 'x'], ['debug', 'hire']):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                PLAY(argv)
        source = (TOOLS / 'play').read_text()
        for cmd in ("'money'", "'teleport'", "'debug'", "'fixture'", "'logistics'", "'console'"):
            self.assertNotIn(f"self.call({cmd}", source)

    def test_price_sets_and_clears_a_food_s_price_and_look_shows_it(self):
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.assertEqual(self.play('buy', 'cart'), 0, self.lines)
        cart = self.session.mock.state['vehicles'][0]
        cart['stock'] = [{'item': 'Hotdog', 'key': 'ba:itemname_hotdog', 'amount': 40}]
        self.assertEqual(self.play('price', cart['id'], 'Hotdog', '14.50'), 0, self.lines)
        self.assertIn('Hotdog: $14.50.', self.lines)
        self.assertEqual(self.play('look'), 0, self.lines)
        self.assertTrue(any('40 Hotdog (price $14.50)' in line for line in self.lines), self.lines)
        self.assertEqual(self.play('price', cart['id'], 'ba:itemname_hotdog', 'auto'), 0, self.lines)
        self.assertIn('Hotdog: automatic price.', self.lines)

    def test_walking_pushes_a_held_cart_into_the_bay_and_keeps_the_clock_stopped(self):
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.session.mock.state['player'].update(x=380., z=210.)
        self.assertEqual(self.play('buy', 'cart'), 0, self.lines)
        cart = self.session.mock.state['vehicles'][0]['id']
        self.session.bridge.call('time', {'speed': 1})
        self.assertEqual(self.play('vehicle', cart, 'enter'), 0, self.lines)
        for _ in range(50):
            if self.session.bridge.call('state')['result']['player']['in_vehicle'] == cart: break
            time.sleep(.05)
        self.session.bridge.call('time', {'pause': True})
        self.assertEqual(self.play('walk', '--to', 'bay:hells-kitchen'), 0, self.lines)
        self.assertIn(f'pushing {cart}', self.lines[0])
        v = self.session.mock.state['vehicles'][0]
        self.assertTrue(v['commissary']['in_bay'])
        self.assertTrue(self.session.mock.state['clock']['paused'])
        self.session.bridge.call('time', {'speed': 1})
        self.assertEqual(self.play('vehicle', cart, 'exit'), 0, self.lines)
        self.assertEqual(self.play('walk', '400', '230'), 0, self.lines)
        self.assertIn('You walked', self.lines[0])
        self.assertEqual(self.play('walk', '400'), 2)
        self.assertEqual(self.play('buy', 'truck'), 0, self.lines)
        truck = self.session.mock.state['vehicles'][1]['id']
        self.session.bridge.call('time', {'speed': 1})
        self.assertEqual(self.play('vehicle', truck, 'enter'), 0, self.lines)
        for _ in range(50):
            if self.session.bridge.call('state')['result']['player']['in_vehicle'] == truck: break
            time.sleep(.05)
        self.assertEqual(self.play('walk', '410', '230'), 1)
        self.assertIn('get out first', self.lines[0])

    def enter(self, vehicle):
        self.session.bridge.call('time', {'speed': 1})
        self.assertEqual(self.play('vehicle', vehicle, 'enter'), 0, self.lines)
        for _ in range(50):
            if self.session.bridge.call('state')['result']['player']['in_vehicle'] == vehicle: break
            time.sleep(.05)
        self.session.bridge.call('time', {'pause': True})

    def test_driving_a_truck_to_its_bay_to_a_building_and_to_a_stop(self):
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.session.mock.state['player'].update(x=0., z=0.)
        self.assertEqual(self.play('buy', 'truck'), 0, self.lines)
        truck = self.session.mock.state['vehicles'][0]['id']
        self.assertEqual(self.play('drive', truck, 'bay:hells-kitchen'), 1, self.lines)
        self.assertIn(f'get in first (vehicle {truck} enter)', self.lines[0])
        self.enter(truck)
        self.assertEqual(self.play('drive', truck, 'bay:hells-kitchen', '--speed', '4'), 2, self.lines)
        self.assertEqual(self.play('drive', truck, 'bay:hells-kitchen'), 0, self.lines)
        self.assertFalse(any('pulled' in line for line in self.lines))
        self.assertTrue(any(line.startswith('Simulated trip: Complete: arrived') for line in self.lines), self.lines)
        self.assertIn('Parked in the bay.', self.lines)
        self.assertTrue(any('parked legally, in the bay at hells-kitchen' in line for line in self.lines), self.lines)
        self.assertTrue(self.session.mock.state['clock']['paused'])
        self.assertTrue(self.session.mock.state['vehicles'][0]['commissary']['in_bay'])
        address = runpy.run_path(str(TOOLS / 'mock-bridge'), run_name='mock_city')['CITY'][3]['key']
        self.assertEqual(self.play('drive', truck, 'address:' + address), 0, self.lines)
        self.assertIn('Parked by the kerb.', self.lines)
        self.assertTrue(any('hatch to the pavement' in line for line in self.lines), self.lines)
        self.assertEqual(self.play('drive', truck, 'stop:1'), 1, self.lines)
        self.assertIn("has 0 stops on today's route (Monday); no stop 1", self.lines[0])
        self.session.bridge.call('route', {'op': 'add_stop', 'vehicle': truck, 'address': 'ba:street_secondavenue#8', 'days': ['monday']})
        self.assertEqual(self.play('drive', truck, 'stop:1'), 0, self.lines)
        self.assertIn('Parked by the kerb.', self.lines)
        self.session.mock.state['commissary']['spaces'].append({'site': 'hells-kitchen', 'vehicle': truck})
        self.session.mock.plans[truck].append({'day': 'monday', 'address': 'bay', 'x': 595., 'z': 220., 'open': 1200, 'close': 1260})
        self.assertEqual(self.play('drive', truck, 'stop:2'), 0, self.lines)
        self.assertIn('Parked in the bay.', self.lines)
        self.session.mock.ride_refusal = 'no route to the destination'
        self.session.mock.self_driving = False
        self.assertEqual(self.play('drive', truck, 'address:' + address), 0, self.lines)
        self.assertIn('Parked by the kerb.', self.lines)
        self.assertEqual(self.play('drive', truck, 'bay:hells-kitchen'), 0, self.lines)
        self.assertIn('Parked in the bay.', self.lines)

    def test_a_walk_from_a_stopped_clock_puts_back_its_speed(self):
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.session.bridge.call('time', {'pause': True, 'speed': 4})
        self.assertEqual(self.play('walk', '400', '230'), 0, self.lines)
        clock = self.session.bridge.call('state')['result']['clock']
        self.assertEqual((clock['paused'], clock['speed']), (True, 4))
        self.assertEqual(self.play('walk', '--to', 'vehicle:no-such-cart'), 1, self.lines)
        clock = self.session.bridge.call('state')['result']['clock']
        self.assertEqual((clock['paused'], clock['speed']), (True, 4))

    def test_the_map_lists_its_filters_and_the_buildings_one_lights(self):
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.assertEqual(self.play('map', 'filters'), 0, self.lines)
        self.assertTrue(any(line.startswith('commissaries:') for line in self.lines), self.lines)
        city = {b['key']: b for b in runpy.run_path(str(TOOLS / 'mock-bridge'), run_name='mock_city')['CITY']}
        for address, filter_ in (('ba:street_fifthavenue#44', 'nightlife'), ('ba:street_broadwaystreet#5', 'offices')):
            self.session.mock.state['player'].update(x=city[address]['x'], z=city[address]['z'])
            first = self.session.bridge.call('map', {'filter': filter_, 'limit': 5})['result']['buildings']
            self.assertIn(address, [x['address'] for x in first], filter_)
        self.assertEqual(self.play('map', 'commissaries', '--limit', '3'), 0, self.lines)
        self.assertIn('buildings lit by commissaries', self.lines[0])
        self.assertEqual(len(self.lines), 4)
        self.assertTrue(all('commissary' in line for line in self.lines[1:]), self.lines)

    def test_a_day_of_living_food_a_home_a_bed_and_sleep(self):
        city = {b['key']: b for b in runpy.run_path(str(TOOLS / 'mock-bridge'), run_name='mock_city')['CITY']}
        burger = next(k for k, b in city.items() if b.get('businessType') == 'ba:businesstype_fastfoodrestaurant')
        furniture = next(k for k, b in city.items() if b.get('businessType') == 'ba:businesstype_furniturestore')
        flat = next(k for k, b in city.items() if b.get('buildingType') == 'ba:buildingtype_residential' and not b.get('businessType'))
        self.session.mock.state['player'].update(x=city[burger]['x'], z=city[burger]['z'])
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.assertEqual(self.play('time', 'until', '+0', '23:00'), 0, self.lines)
        needs = self.session.mock.state['player']['needs']
        self.assertLess(needs['hunger'], 25)
        self.assertFalse(any('needs topped up' in e['text'] for e in self.session.mock.ring))
        self.assertEqual(self.play('look'), 0, self.lines)
        self.assertTrue(any('you are hungry' in line for line in self.lines), self.lines)
        self.assertTrue(any(line == 'Home: none.' for line in self.lines), self.lines)
        self.assertIn('  happiness: No home -20%', self.lines)
        self.session.bridge.call('time', {'speed': 1})
        door = next(t for t in self.session.bridge.call('use', {})['result']['things'] if t.get('address') == burger)
        self.assertEqual(self.play('use', str(door['id'])), 0, self.lines)
        self.assertIn(f"You're now inside {burger}.", self.lines)
        self.assertEqual(self.play('use', self.thing('Cash register')), 0, self.lines)
        self.assertEqual(self.play('ui', 'list'), 0, self.lines)
        self.ui_click(next(line for line in self.lines if 'Burger' in line).split('] ', 1)[1].split(' (option)')[0])
        money = self.session.mock.state['money']
        self.ui_click('Place order')
        self.assertEqual(self.session.mock.state['money'], money - 8)
        hunger = needs['hunger']
        self.assertEqual(self.play('eat'), 0, self.lines)
        self.assertGreater(needs['hunger'], hunger)
        self.assertEqual(self.play('eat'), 1, self.lines)
        self.assertIn('hands are empty', self.lines[0])
        self.assertEqual(self.play('walk', '--to', 'exit'), 0, self.lines)
        self.assertIn('You walked out of', self.lines[0])
        self.ride(flat)
        door = next(t for t in self.session.bridge.call('use', {})['result']['things'] if t.get('address') == flat)
        self.assertTrue(door['for_rent'])
        self.assertEqual(self.play('use', str(door['id'])), 0, self.lines)
        self.ui_click('Rent building')
        self.assertEqual(self.session.mock.read_state()['player']['homes'], [flat])
        self.assertEqual(self.play('look'), 0, self.lines)
        self.assertIn('  happiness: First apartment +10%, 7 days left', self.lines)
        self.assertFalse(any('No home' in line for line in self.lines), self.lines)
        self.ride(furniture)
        door = next(t for t in self.session.bridge.call('use', {})['result']['things'] if t.get('address') == furniture)
        self.assertEqual(self.play('use', str(door['id'])), 0, self.lines)
        self.assertEqual(self.play('use', self.thing('King size bed')), 0, self.lines)
        self.assertEqual(self.play('place', '1', '1'), 1, self.lines)
        self.assertEqual(self.play('use', self.thing('Cash register')), 0, self.lines)
        self.ui_click('Pay')
        self.assertEqual(self.play('walk', '--to', 'exit'), 0, self.lines)
        self.ride(flat)
        door = next(t for t in self.session.bridge.call('use', {})['result']['things'] if t.get('address') == flat)
        self.assertEqual(self.play('use', str(door['id'])), 0, self.lines)
        self.assertEqual(self.play('place', '2', '3', '--rotation', '100'), 0, self.lines)
        self.assertIn('turned 90 degrees', self.lines[0])
        needs['energy'] = 20.
        self.assertEqual(self.play('use', self.thing('Click to sleep')), 0, self.lines)
        self.assertEqual(self.play('ui', 'list'), 0, self.lines)
        slider = next(line for line in self.lines if '(slider' in line).split(']')[0][1:]
        self.assertNotEqual(self.play('ui', 'type', slider, '20000'), 0, self.lines)
        self.session.mock.last_ui.append({'id': 99, 'text': 'Amount', 'kind': 'text field', 'path': 'Loan/Amount', 'value': ''})
        self.assertEqual(self.play('ui', 'type', '99', '20000'), 0, self.lines)
        self.assertIn('Amount: "20000".', self.lines[0])
        self.session.mock.last_ui.pop()
        self.assertEqual(self.play('ui', 'set', slider, '120'), 0, self.lines)
        day_time = self.session.mock.state['clock']['time']
        self.ui_click('Start sleeping')
        self.assertGreater(needs['energy'], 50)
        self.assertNotEqual(self.session.mock.state['clock']['time'], day_time)

    def test_the_licence_needs_the_course_and_a_call_to_the_city(self):
        city = {b['key']: b for b in runpy.run_path(str(TOOLS / 'mock-bridge'), run_name='mock_city')['CITY']}
        school = next(k for k, b in city.items() if b.get('businessType') == 'ba:businesstype_school')
        self.session.mock.state['player'].update(x=city[school]['x'], z=city[school]['z'])
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.assertEqual(self.play('buy', 'cart'), 0, self.lines)
        self.assertEqual(self.play('call', 'list'), 0, self.lines)
        self.assertIn('The City of New York (the_city_of_new_york)', self.lines)
        self.assertEqual(self.play('call', 'the_city_of_new_york'), 0, self.lines)
        self.assertEqual(self.play('ui', 'list'), 0, self.lines)
        self.ui_click(next(line for line in self.lines if 'Buy a licence' in line).split('] ', 1)[1])
        self.assertIsNone(self.session.mock.state['licence']['until_day'])
        self.session.bridge.call('time', {'speed': 1})
        door = next(t for t in self.session.bridge.call('use', {})['result']['things'] if t.get('address') == school)
        self.assertEqual(self.play('use', str(door['id'])), 0, self.lines)
        self.assertEqual(self.play('use', self.thing('Market Demands')), 0, self.lines)
        self.ui_click('Food Safety Course')
        self.assertEqual(self.play('ui', 'list'), 0, self.lines)
        slider = next(line for line in self.lines if '(slider' in line).split(']')[0][1:]
        self.assertEqual(self.play('ui', 'set', slider, '6'), 0, self.lines)
        money = self.session.mock.state['money']
        self.ui_click('Start')
        self.assertTrue(any(line.startswith('Time passed') for line in self.lines) or self.session.mock.state['licence']['course_done'], self.lines)
        self.assertTrue(self.session.mock.state['licence']['course_done'])
        self.assertEqual(self.session.mock.state['money'], money - 150)
        self.licence_by_phone()
        lic = self.session.mock.state['licence']
        self.assertTrue(lic['until_day'])
        self.assertEqual(lic['permits'], 1)

    def test_the_agency_recruits_for_the_fleet_after_the_hr_course(self):
        city = {b['key']: b for b in runpy.run_path(str(TOOLS / 'mock-bridge'), run_name='mock_city')['CITY']}
        school = next(k for k, b in city.items() if b.get('businessType') == 'ba:businesstype_school')
        agency = next(k for k, b in city.items() if b.get('businessType') == 'ba:businesstype_recruitmentagency')
        self.session.mock.state['player'].update(x=city[agency]['x'], z=city[agency]['z'])
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.session.bridge.call('time', {'speed': 1})
        door = next(t for t in self.session.bridge.call('use', {})['result']['things'] if t.get('address') == agency)
        self.assertEqual(self.play('use', str(door['id'])), 0, self.lines)
        self.assertEqual(self.play('use', self.thing('Receptionist')), 0, self.lines)
        self.assertEqual(self.play('ui', 'list'), 0, self.lines)
        self.assertTrue(any('Basic HR course' in line for line in self.lines), self.lines)
        self.ui_click('Hang up')
        self.assertEqual(self.play('walk', '--to', 'exit'), 0, self.lines)
        self.ride(school)
        door = next(t for t in self.session.bridge.call('use', {})['result']['things'] if t.get('address') == school)
        self.assertEqual(self.play('use', str(door['id'])), 0, self.lines)
        self.assertEqual(self.play('use', self.thing('Basic HR')), 0, self.lines)
        self.assertEqual(self.play('ui', 'list'), 0, self.lines)
        slider = next(line for line in self.lines if '(slider' in line).split(']')[0][1:]
        self.assertEqual(self.play('ui', 'set', slider, '4'), 0, self.lines)
        self.ui_click('Start')
        self.assertIn('basic_hr', self.session.mock.life['diplomas'])
        self.assertEqual(self.play('walk', '--to', 'exit'), 0, self.lines)
        self.ride(agency)
        door = next(t for t in self.session.bridge.call('use', {})['result']['things'] if t.get('address') == agency)
        self.assertEqual(self.play('use', str(door['id'])), 0, self.lines)
        self.assertEqual(self.play('use', self.thing('Receptionist')), 0, self.lines)
        self.assertEqual(self.play('ui', 'list'), 0, self.lines)
        self.assertTrue(any('business of your own' in line for line in self.lines), self.lines)
        self.ui_click('Hang up')
        self.assertEqual(self.play('walk', '--to', 'exit'), 0, self.lines)
        self.assertEqual(self.play('buy', 'cart'), 0, self.lines)
        door = next(t for t in self.session.bridge.call('use', {})['result']['things'] if t.get('address') == agency)
        self.assertEqual(self.play('use', str(door['id'])), 0, self.lines)
        self.assertEqual(self.play('use', self.thing('Receptionist')), 0, self.lines)
        self.ui_click('Street food fleet')
        self.ui_click('Confirm')
        self.assertEqual(self.session.mock.dialog, 'agency_form')
        self.ui_click('Customer Service')
        self.assertEqual(self.play('ui', 'list'), 0, self.lines)
        self.assertTrue(any('Part time (toggle, off)' in line for line in self.lines), self.lines)
        self.ui_click('Part time')
        self.assertEqual(self.play('ui', 'list'), 0, self.lines)
        deadline = next(line for line in self.lines if 'Deadline (slider' in line).split(']')[0][1:]
        self.assertEqual(self.play('ui', 'set', deadline, '2'), 0, self.lines)
        money = self.session.mock.state['money']
        self.ui_click('Confirm')
        self.assertEqual(self.session.mock.state['money'], money - 300)
        t = self.session.mock.read_state()['transactions_today'][-1]
        self.assertEqual(t['type'], 'ba:transaction_recruitmentcampaign')
        self.assertEqual(self.play('walk', '--to', 'exit'), 0, self.lines)
        self.assertEqual(self.play('time', 'until', '+1', '12:00'), 0, self.lines)
        self.assertTrue(any('Candidate received' in e['text'] for e in self.session.mock.ring))
        candidate = self.session.mock.life['candidates'][0]['name']
        self.assertEqual(self.play('phone', 'employees'), 0, self.lines)
        self.ui_click('Hire ' + candidate)
        self.ui_click('Close')
        employee = self.session.mock.read_state()['employees'][0]['id']
        cart = self.session.mock.state['vehicles'][0]['id']
        self.assertEqual(self.play('crew', 'assign', cart, employee), 0, self.lines)

    def test_a_taxi_charges_its_fare_and_takes_its_time(self):
        self.session.mock.state['player'].update(x=1440., z=420.)
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.assertEqual(self.play('go', 'ba:street_thirdstreet#6'), 1, self.lines)
        self.assertIn('No taxi is waiting', self.lines[0])
        money, minute = self.session.mock.state['money'], self.session.mock.absolute
        self.ride('ba:street_thirdstreet#6')
        self.assertLess(self.session.mock.state['money'], money)
        self.assertGreater(self.session.mock.absolute, minute)
        t = self.session.mock.read_state()['transactions_today'][-1]
        self.assertEqual(t['type'], 'ba:transaction_taxiride')

    def test_controls_refuse_outside_a_playtest_save_and_past_the_speed_cap(self):
        self.assertEqual(self.play('buy', 'cart'), 2)
        self.assertIn("starts with 'FT playtest'", self.lines[0])
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.assertEqual(self.play('time', 'speed', '60'), 2)
        self.assertEqual(self.play('save', 'FT mine'), 2)
        self.assertEqual(self.play('load', 'FT mock'), 2)
        self.assertEqual(self.play('vehicle', 'cart-1', 'teleport'), 2)

    def test_a_blind_week_start_with_the_referee_watching(self):
        self.session.mock.state['player'].update(x=1440., z=420.)
        self.session.bridge.call('save', {'name': 'FT playtest'})
        self.assertEqual(self.play('places', '--radius', '500'), 0)
        self.assertFalse(any('demand' in line or 'appetite' in line for line in self.lines))
        commissary = next(line for line in self.lines if 'commissary' in line)
        address = commissary.split()[2]
        self.ride(address)
        self.assertEqual(self.play('buy', 'cart'), 0, self.lines)
        cart = self.session.mock.state['vehicles'][0]['id']
        self.assertEqual(self.play('vehicle', cart, 'rent_bay'), 0, self.lines)
        with self.session.mock.lock:
            self.session.mock.state['licence'].update(course_done=True)
        self.licence_by_phone()
        employee = self.hire_candidate()
        self.assertEqual(self.play('crew', 'assign', cart, employee), 0, self.lines)
        self.assertEqual(self.play('order', 'hells-kitchen', 'ba:itemname_hotdoggrill', '1', 'Hotdog', '1'), 0, self.lines)
        self.assertEqual(self.play('route', 'add', cart, 'ba:street_thirdstreet#6'), 0, self.lines)
        self.assertEqual(self.play('look'), 0)
        self.assertTrue(any('On order' in line for line in self.lines))

        referee_bridge = pt_bridge(self.session)
        referee = pt.Run(referee_bridge, Path(self.folder.name) / 'w', log=lambda *_: None)
        import threading
        result = {}
        watcher = threading.Thread(target=lambda: result.update(code=referee.watch(self.stop, poll_s=.05, polls=400)))
        watcher.start()
        self.assertEqual(self.play('time', 'until', '+1', '08:05'), 0, self.lines)
        self.assertEqual(self.play('vehicle', cart, 'enter'), 0, self.lines)
        self.assertEqual(self.play('time', 'speed', '1'), 0)
        import time as clock
        deadline = clock.time() + 5
        while self.session.mock.state['player']['in_vehicle'] != cart and clock.time() < deadline: clock.sleep(.02)
        for argv in (('vehicle', cart, 'take', 'ba:itemname_hotdoggrill'), ('vehicle', cart, 'restock'), ('vehicle', cart, 'exit'),
                     ('time', 'pause'), ('crew', 'auto', cart), ('time', 'until', '+1', '06:00')):
            self.assertEqual(self.play(*argv), 0, (argv, self.lines))
        clock.sleep(.5)
        self.assertFalse(Path(self.stop).exists())
        with self.session.mock.lock:
            line = next(s for s in self.session.mock.state['commissary']['stock'] if s['key'] == HOTDOG)
            line['amount'] -= 3
        self.assertEqual(self.play('time', 'until', '+1', '06:00'), 0)
        watcher.join(30)
        self.assertEqual(result.get('code'), 2)
        reason = Path(self.stop).read_text()
        self.assertIn('stock', reason)
        self.assertTrue(self.session.mock.state['clock']['paused'])
        self.assertEqual(self.play('time', 'speed', '5'), 2)
        self.assertIn('referee stopped', self.lines[0])
        ledger = pt.read_ledger(Path(self.folder.name) / 'w' / 'ledger.csv')
        self.assertTrue(ledger)


def pt_bridge(session):
    """A second client on the same mock, as the referee runs its own beside the tester's."""
    from ftlib.bridge import Bridge
    from offline_transport import MemoryHTTP
    bridge = Bridge(session.url)
    bridge.http = MemoryHTTP(session.mock)
    return bridge
