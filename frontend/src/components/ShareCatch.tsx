type ShareCatchProps = {
  platform: string;
};

export default function ShareCatch({ platform }: ShareCatchProps) {
  return (
    <div className="share-catch pointer-events-none absolute inset-0 z-[12]" aria-hidden="true">
      <span className="share-catch-streak" />
      <span className="share-catch-label">{platform}</span>
    </div>
  );
}
