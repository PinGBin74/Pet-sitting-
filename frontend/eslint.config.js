import js from '@eslint/js';
import pluginVue from 'eslint-plugin-vue';
import globals from 'globals';
import prettier from 'eslint-config-prettier';

export default [
    // The generated schemas are checked by the pipeline against openapi.yaml, not by the linter
    {
        ignores: [
            'dist/',
            'node_modules/',
            'playwright-report/',
            'test-results/',
            'src/api/schemas.js',
            'src/api/validators.js',
        ],
    },
    js.configs.recommended,
    ...pluginVue.configs['flat/recommended'],
    {
        languageOptions: {
            ecmaVersion: 'latest',
            sourceType: 'module',
            globals: { ...globals.browser, ...globals.node },
        },
        rules: {
            // v-html renders data as markup: cross-site scripting
            'vue/no-v-html': 'error',
            'vue/multi-word-component-names': 'error',
            'no-unused-vars': ['error', { argsIgnorePattern: '^_', varsIgnorePattern: '^_' }],
            eqeqeq: 'error',
        },
    },
    prettier,
];
