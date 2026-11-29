import type { Label as DisplayLabel } from "./types";
import compat = require("./compat");
export type { Label } from "./types";

export interface Item {
    title(): string;
}

export type ID = string | number;

export abstract class Base {
    abstract load(id: ID): Promise<Item>;
}

export const Card = (id: ID) => <article>{id}</article>;
