type ShareCatchProps = {
  platform: string;
};

export default function ShareCatch({ platform }: ShareCatchProps) {
  return (
    <p className="share-catch" role="status">
      {platform} recibido
    </p>
  );
}
