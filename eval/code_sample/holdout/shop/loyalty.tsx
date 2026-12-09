type Member = { email: string; points: number };

declare const analytics:
  | { track(event: string, properties?: Record<string, string>): void }
  | undefined;

type LoyaltyProps = {
  member: Member;
  onRedeem(): void;
};

export function LoyaltyCard({ member, onRedeem }: LoyaltyProps) {
  function requestReward() {
    const { email, points } = member;

    if (points < 100) {
      window.console.warn("Saldo insuficiente para el canje de %s", email); // expect: pii_in_logs
      return;
    }

    analytics?.track("loyalty_reward_requested", { email }); // expect: pii_to_third_party
    onRedeem();
  }

  return (
    <section>
      <p>{member.points} puntos disponibles</p>
      <button type="button" onClick={requestReward}>Solicitar canje</button>
    </section>
  );
}
