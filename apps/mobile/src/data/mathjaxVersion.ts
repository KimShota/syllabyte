/**
 * MathJax's version module reads its package.json through Node's require and __dirname unless a global
 * PACKAGE_VERSION is set, which crashes the app (React Native and the web have neither). Imported before MathJax.
 */
import pkg from "mathjax-full/package.json";

(globalThis as { PACKAGE_VERSION?: string }).PACKAGE_VERSION = pkg.version;
