/**
 * Metro 配置：在 Expo 默认配置上，接入共享包的源码：packages/chat-ui（对话的事件归约、SSE、接口 hooks）、
 * packages/web-core（请求、错误）。
 *
 * ★ 它们在 App 目录之外（package.json 里 link: 过去），要加进 watchFolders 才会被打包。
 * ★ 它们里面的第三方 import（react、@tanstack/react-query）一律从 App 自己的 node_modules 取：
 *   旁边还有网页前端装的那一份，取到它就是两个 React，hooks 直接报错。
 */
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

// 正式包里的服务器地址只能打包时给（src/lib/session.tsx）：没给就停，不要打出一个连不上、或连到别家的包
const transformOptions = config.transformer.getTransformOptions;
config.transformer.getTransformOptions = async (entryPoints, options, getDependenciesOf) => {
  if (!options.dev && !/^https:\/\/./.test(process.env.EXPO_PUBLIC_DEFAULT_SERVER ?? "")) {
    throw new Error("打正式包要给服务器地址：EXPO_PUBLIC_DEFAULT_SERVER=https://…");
  }
  return transformOptions(entryPoints, options, getDependenciesOf);
};

module.exports = config;
