import type { GwTool } from "@/api/mcp-gateway";

export interface Param {
  name: string;
  type: string;
  about: string;
  required: boolean;
  options?: (string | number | boolean)[];
}

interface Property {
  type?: string | string[];
  description?: string;
  title?: string;
  enum?: Param["options"];
  anyOf?: Property[];
}

function typeOf({ type, anyOf }: Property): string {
  const one = Array.isArray(type) ? type.find((x) => x !== "null") : type;
  return one ?? anyOf?.map(typeOf).find((x) => x !== "null") ?? "any";
}

export function paramsOf({ input_schema }: GwTool): Param[] {
  const properties = (input_schema.properties ?? {}) as Record<string, Property>;
  const required = Array.isArray(input_schema.required) ? (input_schema.required as string[]) : [];
  return Object.entries(properties)
    .map(([name, one]) => ({
      name,
      type: typeOf(one ?? {}),
      about: one?.description ?? one?.title ?? "",
      required: required.includes(name),
      options: one?.enum ?? one?.anyOf?.find((x) => x.enum)?.enum,
    }))
    .sort((a, b) => Number(b.required) - Number(a.required));
}

export const isPlain = ({ type }: Param) => ["string", "integer", "number", "boolean"].includes(type);

export type Values = Record<string, unknown>;

export class BadJson extends Error {
  constructor(readonly param: string) {
    super(param);
  }
}

export function argumentsOf(params: Param[], values: Values): Values {
  const given = params
    .filter((one) => values[one.name] !== undefined && values[one.name] !== null && values[one.name] !== "")
    .map((one) => [one.name, isPlain(one) || one.options ? values[one.name] : parsed(one.name, String(values[one.name]))]);
  return Object.fromEntries(given) as Values;
}

function parsed(name: string, text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    throw new BadJson(name);
  }
}
