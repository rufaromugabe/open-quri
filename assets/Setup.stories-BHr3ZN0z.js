import{D as m,c as s,S as p}from"./DesktopSetupPage-aJs2Oqtk.js";import"./iframe-BNYlI8oC.js";import"./preload-helper-PPVm8Dsz.js";import"./queryClient-CQOHGbZt.js";import"./useBaseQuery-BV7N2fR-.js";import"./useQuery-CoGA7mO9.js";import"./button-BVvUTzsM.js";import"./index-zzvwn3tL.js";import"./index-BP1BFjtu.js";import"./bundle-mjs-Bbg69IUi.js";import"./utils-DFkqoX9a.js";import"./dialog-kcVcnpe-.js";import"./index-C8r8Vfi4.js";import"./index-BmWzv9he.js";import"./index-CIlQJzd3.js";import"./index-BLtK_-Nj.js";import"./index-DXiSNna3.js";import"./index-BJY5S4RU.js";import"./index-BRaA3cZ6.js";import"./index-BmP8by87.js";import"./x-BZqzzUko.js";import"./createLucideIcon-D0XBj_pR.js";import"./collapsible-CV6-l6xr.js";import"./chevron-right-DrH_K7e7.js";import"./badge-CLRwObcV.js";import"./card-B5XaM1hb.js";import"./input-CLQA7gPG.js";import"./label-BfwHCXB4.js";import"./index-DiXCnoAO.js";import"./check-_Uai12qU.js";import"./copy-CanhmZhM.js";import"./index-BNGhZsQ1.js";import"./index-D5sgqM1n.js";import"./index-vnhH9lRl.js";import"./circle-Bd-j9YCY.js";import"./sparkles-B5uBwx3i.js";import"./sun-CfYOOx-B.js";import"./circle-user-CRT45wx3.js";const{expect:a,screen:e,userEvent:c}=__STORYBOOK_MODULE_TEST__,J={title:"Components/desktop-setup/Setup",component:m,parameters:{layout:"fullscreen",docs:{description:{component:"デスクトップアプリを初めて起動したときの準備。Quriへのログイン、AIへの接続の順に1つずつ見せます。"}}},args:{page:"setup",bridge:s(p.signedOut)}},t={},r={play:async()=>{await c.click(await e.findByRole("button",{name:"ブラウザでログイン"})),await a(e.getByText(/QURI-1234 であることを確かめて/)).toBeVisible()}},i={args:{bridge:s(p.signedIn)}},o={args:{bridge:s(p.signedIn)},play:async()=>{await c.click(await e.findByRole("button",{name:"ブラウザでサインイン"})),await a(e.getByRole("button",{name:"URLをコピー"})).toBeVisible(),await a(document.documentElement.scrollWidth).toBeLessThanOrEqual(window.innerWidth)}},n={args:{bridge:s(p.signedIn)},play:async()=>{await c.click(await e.findByRole("radio",{name:"OpenAIのAPIキー"})),await a(e.getByLabelText("APIキー")).toBeVisible()}};t.parameters={...t.parameters,docs:{...t.parameters?.docs,source:{originalSource:"{}",...t.parameters?.docs?.source},description:{story:"1つめの手順。",...t.parameters?.docs?.description}}};r.parameters={...r.parameters,docs:{...r.parameters?.docs,source:{originalSource:`{
  play: async () => {
    await userEvent.click(await screen.findByRole('button', {
      name: 'ブラウザでログイン'
    }));
    await expect(screen.getByText(/QURI-1234 であることを確かめて/)).toBeVisible();
  }
}`,...r.parameters?.docs?.source},description:{story:"ブラウザでの承認を待っているとき。ブラウザに出たコードと見比べられます。",...r.parameters?.docs?.description}}};i.parameters={...i.parameters,docs:{...i.parameters?.docs,source:{originalSource:`{
  args: {
    bridge: createDesktopBridge(SETUP_STATUS.signedIn)
  }
}`,...i.parameters?.docs?.source},description:{story:"2つめの手順。選んだ方法の操作だけを見せます。",...i.parameters?.docs?.description}}};o.parameters={...o.parameters,docs:{...o.parameters?.docs,source:{originalSource:`{
  args: {
    bridge: createDesktopBridge(SETUP_STATUS.signedIn)
  },
  play: async () => {
    await userEvent.click(await screen.findByRole('button', {
      name: 'ブラウザでサインイン'
    }));
    await expect(screen.getByRole('button', {
      name: 'URLをコピー'
    })).toBeVisible();
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(window.innerWidth);
  }
}`,...o.parameters?.docs?.source},description:{story:"2つめの手順で、ブラウザでのサインインを待っているとき。",...o.parameters?.docs?.description}}};n.parameters={...n.parameters,docs:{...n.parameters?.docs,source:{originalSource:`{
  args: {
    bridge: createDesktopBridge(SETUP_STATUS.signedIn)
  },
  play: async () => {
    await userEvent.click(await screen.findByRole('radio', {
      name: 'OpenAIのAPIキー'
    }));
    await expect(screen.getByLabelText('APIキー')).toBeVisible();
  }
}`,...n.parameters?.docs?.source},description:{story:"2つめの手順で、APIキーを選んだとき。",...n.parameters?.docs?.description}}};const N=["SignInToQuri","WaitingForQuriSignIn","ConnectToAi","WaitingForChatGptSignIn","ConnectWithApiKey"];export{i as ConnectToAi,n as ConnectWithApiKey,t as SignInToQuri,o as WaitingForChatGptSignIn,r as WaitingForQuriSignIn,N as __namedExportsOrder,J as default};
