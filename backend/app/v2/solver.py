"""Weighted set cover, including prerequisite effort. No optimization dependency."""
from decimal import Decimal


def solve(targets, actions, allow_manual=False):
    targets = sorted(set(targets))
    catalog = {a['id']: a for a in actions if a.get('eligible', True) and (allow_manual or a.get('outcome') != 'manual_review_only')}

    def closure(action_id, visiting=None):
        visiting = set() if visiting is None else visiting
        if action_id not in catalog or action_id in visiting: return None
        result = {action_id}
        for dependency in catalog[action_id].get('dependencies', []):
            child = closure(dependency, visiting | {action_id})
            if child is None: return None
            result |= child
        return frozenset(result)

    closures = {key: closure(key) for key in catalog}
    available = sorted(key for key, value in closures.items() if value is not None)
    cover = {key: set(catalog[key]['finding_ids']) & set(targets) for key in available}
    reachable = set().union(*(cover[key] for key in available)) if available else set()
    uncovered = sorted(set(targets) - reachable)
    bits = {target: 1 << i for i, target in enumerate(sorted(reachable))}
    masks = {key: sum(bits[f] for f in cover[key]) for key in available}
    goal = sum(bits.values())

    def rank(selected):
        return (sum((Decimal(str(catalog[key]['estimated_effort_minutes'])) for key in selected), Decimal(0)), len(selected), tuple(sorted(selected)))

    def mask_of(selected):
        result = 0
        for key in selected: result |= masks[key]
        return result

    exact = len(available) <= 20 and len(targets) <= 30
    selected = frozenset()
    visited = 0
    if exact and goal:
        best = None
        seen = set()

        def search(current, mask):
            nonlocal best, visited
            if current in seen: return
            seen.add(current); visited += 1
            current_rank = rank(current)
            if mask == goal:
                if best is None or current_rank < rank(best): best = current
                return
            if best is not None and current_rank[:2] >= rank(best)[:2]: return
            remaining = [f for f in sorted(reachable) if not mask & bits[f]]
            target = min(remaining, key=lambda f: (sum(f in cover[k] for k in available), f))
            for key in available:
                if target in cover[key]:
                    new = current | closures[key]
                    search(new, mask | mask_of(new))
        search(frozenset(), 0)
        selected = best or frozenset()
    elif goal:
        mask = 0
        while mask != goal:
            choices = []
            for key in available:
                new = closures[key] - selected
                added_mask = mask_of(new) & ~mask
                gain = added_mask.bit_count()
                if gain:
                    cost, count, ids = rank(new)
                    choices.append((cost / gain, cost, count, ids, key))
            if not choices: break
            key = min(choices)[-1]
            selected |= closures[key]
            mask = mask_of(selected)
        # Deterministic removal of redundant actions, preserving dependencies.
        for key in sorted(selected, reverse=True):
            attempt = selected - {key}
            if mask_of(attempt) == goal and all(set(catalog[k].get('dependencies', [])) <= attempt for k in attempt): selected = attempt
    return {'selected_action_ids': sorted(selected), 'objective_effort_minutes': float(rank(selected)[0]),
            'solver_method': 'exact_branch_and_bound' if exact else 'greedy_cost_per_new_finding',
            'uncovered_ids': uncovered, 'feasible': not uncovered,
            'details': {'admissible_actions': len(available), 'target_findings': len(targets), 'states_visited': visited,
                        'optimality': 'exact' if exact and not uncovered else 'exact_for_coverable_subset' if exact else 'heuristic_no_optimality_guarantee',
                        'tie_break': 'total effort, action count, lexicographic stable action IDs',
                        'dependency_blocked_action_ids': sorted(k for k, c in closures.items() if c is None)}}
