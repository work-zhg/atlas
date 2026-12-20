/** 构建时内联的 NEXT_PUBLIC_*：消费方（Next）会替换成字面量，这里只给类型 */
declare const process: { env: Record<string, string | undefined> };
