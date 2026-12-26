export function ChatActivity({ label = 'در حال بررسی…' }: { label?: string }) {
  return <div role="status" className="flex items-center gap-2.5 text-sm text-analytical">
    <span>{label}</span>
    <span aria-hidden className="flex h-5 items-center gap-[3px] text-primary">
      {[8, 14, 19, 14, 8].map((height, index) => <span key={index}
        className="w-[3px] rounded-full bg-current motion-safe:animate-chat-wave"
        style={{ height, animationDelay: `${index * 100}ms` }} />)}
    </span>
  </div>;
}
