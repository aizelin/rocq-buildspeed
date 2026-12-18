From Stdlib Require Import Arith Lia List ZArith.
Require Import Mini.Base.

Lemma left_sum : forall n, double n = 2 * n.
Proof. intro n; unfold double; lia. Qed.

Lemma left_slow : Z.of_nat (fold_left Nat.add (seq 0 1000) 0) = 499500%Z.
Proof. vm_compute; reflexivity. Qed.
