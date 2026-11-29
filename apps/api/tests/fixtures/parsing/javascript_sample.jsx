import View, { render as draw } from "./view";
import "./styles";
export * as helpers from "./helpers";
export { read as load } from "./data";

const legacy = require("./legacy");
const lazy = import(/* preload */ `./lazy`);
const computed = import(`./${name}`);
const indirect = loader.require("./elsewhere");

export function* rows() {
    yield <View />;
}

export class Panel {
    #title() {
        return "Dependencies";
    }

    render() {
        function label() { return "Map"; }
        return <View title={label()} />;
    }
}

const Toolbar = () => <View title="Tools" />;
