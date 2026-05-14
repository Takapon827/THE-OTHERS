public class test {
    public static void main(String[] args){
        String input="JNPGCZBUXHJAVWXGWIZAXTIQYMRRSSYDNUWCJYVZVZZCYZYKWUMOJNZYUJIKCWXUVDDNOYJDXYIXADXJYZNZTSNQDXGUBYSZPRCRPQYIPTXCSIHNZXWFWSQKVYOHWIZJYWZDQSLPIFXRYWYLXWWYDCBWIKJQGWSUXPHCORZXSXLWWOIZPIMQXCWVCMAYWKKPRNWAYYATXCHQCZKTIWIRLOZVQWKXZGYRZUQJXDJQQYMYLNBZXWWMJXPZXKYPGWRETBPPDHUMQMKNUYHFGQKHMYKJKWYTIBZSTOZFHLQVYXLGCNIEXQFAGBWAFMXSWXTCWZKXSAXUZFLUYPWIGKWYUDTOOYYWZYQZXDVJSYSTGJWXNZGZOZSZCXCHZERWCIWYTIPQRWXZWCYYQYUWTNGZXZUBYKYVZWPEKOYZNWKYGPOYXLTWYYTAFYXPXXQWCWSZLMXRGKVCCWLANWWCBZYWLIRYGJRHMKWVBWXWGRLETQNZHYAQUTZK";
        StringBuilder sb= new StringBuilder(input.length());
        for (int i = 0; i<input.length();i++){
            char c =input.charAt(i);
            if(c != 'W') sb.append(c);
        }

        char[] a= sb.toString().toCharArray();

        for (int i=0; i<a.length; i++){
            if(a[i]=='X'){
                int j=i+3;
                if(j<a.length && a[j] != 'X'){
                    a[j]='E';
                }
            }
        }

        StringBuilder out =new StringBuilder(a.length);
        for (int i=0; i<a.length;){
            if(a[i] == 'Y' && i+1 < a.length && a[i+1] =='Z'){
                out.append('E');
                i+=2;
            } else{
                out.append(a[i]);
                i++;
            }
        }
        System.out.print(out.toString());
    }
}