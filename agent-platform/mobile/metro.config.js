const path = require("path");
const { getDefaultConfig } = require("expo/metro-config");

const config = getDefaultConfig(__dirname);
const shared = ["chat-ui", "web-core"].map((name) => path.resolve(__dirname, "../../packages", name));

config.watchFolders = [...(config.watchFolders ?? []), ...shared];

const appAnchor = path.join(__dirname, "package.json");
const isBare = (name) => !name.startsWith(".") && !path.isAbsolute(name);
config.resolver.resolveRequest = (context, moduleName, platform) => {
  if (isBare(moduleName) && shared.some((dir) => context.originModulePath.startsWith(dir + path.sep))) {
    return context.resolveRequest({ ...context, originModulePath: appAnchor }, moduleName, platform);
  }
  return context.resolveRequest(context, moduleName, platform);
};

const transformOptions = config.transformer.getTransformOptions;
config.transformer.getTransformOptions = async (entryPoints, options, getDependenciesOf) => {
  if (!options.dev && !/^https:\/\/./.test(process.env.EXPO_PUBLIC_DEFAULT_SERVER ?? "")) {
    throw new Error("打正式包要给服务器地址：EXPO_PUBLIC_DEFAULT_SERVER=https://…");
  }
  return transformOptions(entryPoints, options, getDependenciesOf);
};

module.exports = config;
