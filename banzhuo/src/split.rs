//! 分帳的計算規則。只處理整數，不碰資料庫與網路，所以可以單獨測試。

use serde::Serialize;

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Transfer {
    pub from: i64,
    pub to: i64,
    pub amount: i64,
}

/// 依份數分攤 `total` 元，回傳每個人的金額，加總一定等於 `total`。
///
/// 除不盡時，先給小數部分最大的人多付 1 元；小數相同時從第 `turn` 個人開始輪流，
/// 這樣多付 1 元的人每次不同，不會總是同一個人吃虧。
pub fn split(total: i64, weights: &[i64], turn: usize) -> Vec<i64> {
    let people = weights.len();
    let sum: i64 = weights.iter().sum();
    assert!(total >= 0 && sum > 0 && weights.iter().all(|&w| w > 0));

    let mut shares: Vec<i64> = weights.iter().map(|w| total * w / sum).collect();
    let left = total - shares.iter().sum::<i64>();

    let mut order: Vec<usize> = (0..people).collect();
    order.sort_by_key(|&i| (-(total * weights[i] % sum), (i + people - turn % people) % people));
    for &i in order.iter().take(left as usize) {
        shares[i] += 1;
    }
    shares
}

/// 由每個人的餘額算出還款方式。正數是別人欠他，負數是他欠別人。
///
/// 先處理金額剛好相同的兩個人，再讓欠最多的還給應收最多的。
/// 轉帳次數最多是人數減 1，但不保證是理論上的最少次數。
pub fn settle(balances: &[(i64, i64)]) -> Vec<Transfer> {
    debug_assert_eq!(balances.iter().map(|b| b.1).sum::<i64>(), 0);
    let mut debts: Vec<(i64, i64)> = balances.iter().filter(|b| b.1 < 0).map(|b| (b.0, -b.1)).collect();
    let mut credits: Vec<(i64, i64)> = balances.iter().filter(|b| b.1 > 0).copied().collect();
    let mut transfers = Vec::new();

    debts.retain(|&(from, amount)| {
        let Some(i) = credits.iter().position(|c| c.1 == amount) else {
            return true;
        };
        let (to, _) = credits.remove(i);
        transfers.push(Transfer { from, to, amount });
        false
    });

    while !debts.is_empty() && !credits.is_empty() {
        // 金額相同時取編號小的，結果才會固定
        debts.sort_by_key(|&(id, amount)| (-amount, id));
        credits.sort_by_key(|&(id, amount)| (-amount, id));
        let amount = debts[0].1.min(credits[0].1);
        transfers.push(Transfer { from: debts[0].0, to: credits[0].0, amount });
        debts[0].1 -= amount;
        credits[0].1 -= amount;
        debts.retain(|d| d.1 > 0);
        credits.retain(|c| c.1 > 0);
    }
    transfers
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;

    /// 固定種子的簡易亂數，每次測試的資料都相同，失敗時才能重現。
    struct Random(u64);
    impl Random {
        fn below(&mut self, limit: u64) -> i64 {
            self.0 ^= self.0 << 13;
            self.0 ^= self.0 >> 7;
            self.0 ^= self.0 << 17;
            (self.0 % limit) as i64
        }
    }

    #[test]
    fn divides_evenly() {
        assert_eq!(split(300, &[1, 1, 1], 0), [100, 100, 100]);
    }

    #[test]
    fn remainder_goes_to_a_different_person_each_turn() {
        assert_eq!(split(100, &[1, 1, 1], 0), [34, 33, 33]);
        assert_eq!(split(100, &[1, 1, 1], 1), [33, 34, 33]);
        assert_eq!(split(100, &[1, 1, 1], 2), [33, 33, 34]);
        assert_eq!(split(100, &[1, 1, 1], 3), [34, 33, 33]);
        assert_eq!(split(200, &[1, 1, 1], 2), [67, 66, 67]); // 剩 2 元，從第 3 個人開始輪
    }

    #[test]
    fn respects_weights() {
        assert_eq!(split(400, &[1, 2, 1], 0), [100, 200, 100]);
        assert_eq!(split(100, &[1, 2], 0), [33, 67]); // 66.67 的小數較大，所以由第 2 個人多付
    }

    #[test]
    fn handles_small_and_zero_totals() {
        assert_eq!(split(1, &[1, 1, 1], 1), [0, 1, 0]);
        assert_eq!(split(0, &[1, 1], 0), [0, 0]);
        assert_eq!(split(99, &[1], 7), [99]);
    }

    #[test]
    fn shares_always_add_up_and_stay_fair() {
        let mut random = Random(42);
        for _ in 0..5000 {
            let people = 1 + random.below(20) as usize;
            let weights: Vec<i64> = (0..people).map(|_| 1 + random.below(10)).collect();
            let total = random.below(10_000_000);
            let shares = split(total, &weights, random.below(50) as usize);
            assert_eq!(shares.iter().sum::<i64>(), total);
            let sum: i64 = weights.iter().sum();
            for (share, weight) in shares.iter().zip(&weights) {
                let exact = total as f64 * *weight as f64 / sum as f64;
                assert!((*share as f64 - exact).abs() < 1.0, "{share} 與精確值 {exact} 差超過 1 元");
            }
        }
    }

    #[test]
    fn nothing_to_settle() {
        assert_eq!(settle(&[]), []);
        assert_eq!(settle(&[(1, 0), (2, 0)]), []);
    }

    #[test]
    fn debtor_pays_creditor() {
        assert_eq!(settle(&[(1, 50), (2, -50)]), [Transfer { from: 2, to: 1, amount: 50 }]);
    }

    #[test]
    fn equal_amounts_are_paired_first() {
        // 若只用「欠最多的還給應收最多的」，這組需要 4 次；先把相同的 40 元配對只要 3 次
        let transfers = settle(&[(1, 50), (2, 40), (3, -40), (4, -30), (5, -20)]);
        assert!(transfers.contains(&Transfer { from: 3, to: 2, amount: 40 }));
        assert_eq!(transfers.len(), 3);
    }

    #[test]
    fn settling_clears_every_balance() {
        let mut random = Random(7);
        for _ in 0..3000 {
            let people = 2 + random.below(12);
            let mut balances: Vec<(i64, i64)> = (0..people).map(|id| (id, random.below(2001) - 1000)).collect();
            balances[0].1 -= balances.iter().map(|b| b.1).sum::<i64>();

            let transfers = settle(&balances);
            assert!(transfers.len() < people as usize);
            let mut left: HashMap<i64, i64> = balances.into_iter().collect();
            for Transfer { from, to, amount } in transfers {
                assert!(amount > 0 && from != to);
                *left.get_mut(&from).unwrap() += amount;
                *left.get_mut(&to).unwrap() -= amount;
            }
            assert!(left.values().all(|&amount| amount == 0));
        }
    }
}
