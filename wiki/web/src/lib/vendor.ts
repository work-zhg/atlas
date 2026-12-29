const BASE = `${process.env.NEXT_PUBLIC_BASE_PATH ?? ""}/vendor/`;

export function vendorUrl(name: string): string {
  return new URL(BASE + name, window.location.origin).href;
}

export function loadScript(name: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = vendorUrl(name);
    script.onload = () => resolve();
    script.onerror = () => reject(new Error(`${name} 加载失败`));
    document.head.append(script);
  });
}
