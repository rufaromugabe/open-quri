import{j as t,P as x,r as S}from"./iframe-BNYlI8oC.js";import{m as T}from"./mock-sidebar-data-BfMJ11dv.js";import"./index-BJY5S4RU.js";import"./api-context-D0LjCZhv.js";import{S as g}from"./SidebarContent-pVpxKq48.js";import"./themeStore-B-rksPVZ.js";import{D as m}from"./DesktopLayout-wzu0CD1o.js";import"./preload-helper-PPVm8Dsz.js";import"./index-BRaA3cZ6.js";import"./createLucideIcon-D0XBj_pR.js";import"./utils-DFkqoX9a.js";import"./bundle-mjs-Bbg69IUi.js";import"./messages-DSML--kh.js";import"./dropdown-menu-_F3CIrZ9.js";import"./index-BmWzv9he.js";import"./index-zzvwn3tL.js";import"./index-DXiSNna3.js";import"./index-BNGhZsQ1.js";import"./index-CIlQJzd3.js";import"./index-BLtK_-Nj.js";import"./index-BmP8by87.js";import"./index-uMFyIm90.js";import"./index-D5sgqM1n.js";import"./chevron-right-DrH_K7e7.js";import"./check-_Uai12qU.js";import"./editable-chat-list-CcFpJD7n.js";import"./button-BVvUTzsM.js";import"./index-BP1BFjtu.js";import"./dialog-kcVcnpe-.js";import"./index-C8r8Vfi4.js";import"./x-BZqzzUko.js";import"./content-locale-9khfdY9a.js";import"./plus-CyuYGZXZ.js";import"./circle-user-CRT45wx3.js";import"./chevron-down-CgAoRXO3.js";import"./settings-CRn4w_Gb.js";import"./sun-CfYOOx-B.js";import"./log-out-BQWldhal.js";import"./circle-check-DOZ8MWyU.js";import"./clock-BOwrmCDE.js";import"./middleware-3xuusGPK.js";import"./chevron-left-CXZxQrJL.js";const{expect:c,fn:n,within:h}=__STORYBOOK_MODULE_TEST__,nt={title:"Shells/desktop/DesktopLayout",component:m,parameters:{layout:"fullscreen"},args:{sidebar:t.jsx(g,{...T}),sidebarOpen:!0,onToggleSidebar:n(),onBack:n(),onForward:n(),children:null},render:function(e){const[d,l]=S.useState(e.sidebarOpen);return t.jsx(m,{...e,sidebarOpen:d,onToggleSidebar:()=>l(u=>!u),children:t.jsx("div",{className:"p-8 text-sm text-muted-foreground",children:"本文"})})}},o={args:{title:"Attention機構の直感的な理解"}},i={args:{sidebarOpen:!1}},a={decorators:[r=>t.jsx(x,{dir:"rtl",children:t.jsx("div",{dir:"rtl",children:t.jsx(r,{})})})]},p="Transformer の Self-Attention で、Query・Key・Value の行列をどう計算し、スケーリングとソフトマックスを経て出力を得るかを、具体的な数値の例で一つずつ確かめたい",s={args:{title:p},decorators:[r=>t.jsx("div",{className:"w-[720px]",children:t.jsx(r,{})})],play:async({canvasElement:r})=>{const e=h(r).getByText(p);await c(e.scrollWidth).toBeGreaterThan(e.clientWidth),await c(e).toHaveAttribute("title",p)}};o.parameters={...o.parameters,docs:{...o.parameters?.docs,source:{originalSource:`{
  args: {
    title: 'Attention機構の直感的な理解'
  }
}`,...o.parameters?.docs?.source}}};i.parameters={...i.parameters,docs:{...i.parameters?.docs,source:{originalSource:`{
  args: {
    sidebarOpen: false
  }
}`,...i.parameters?.docs?.source}}};a.parameters={...a.parameters,docs:{...a.parameters?.docs,source:{originalSource:`{
  decorators: [Story => <DirectionProvider dir="rtl">
        <div dir="rtl">
          <Story />
        </div>
      </DirectionProvider>]
}`,...a.parameters?.docs?.source}}};s.parameters={...s.parameters,docs:{...s.parameters?.docs,source:{originalSource:`{
  args: {
    title: LONG_TITLE
  },
  decorators: [Story => <div className="w-[720px]">
        <Story />
      </div>],
  play: async ({
    canvasElement
  }) => {
    const title = within(canvasElement).getByText(LONG_TITLE);
    await expect(title.scrollWidth).toBeGreaterThan(title.clientWidth);
    await expect(title).toHaveAttribute('title', LONG_TITLE);
  }
}`,...s.parameters?.docs?.source}}};const pt=["SidebarOpen","SidebarClosed","RightToLeft","LongTitle"];export{s as LongTitle,a as RightToLeft,i as SidebarClosed,o as SidebarOpen,pt as __namedExportsOrder,nt as default};
